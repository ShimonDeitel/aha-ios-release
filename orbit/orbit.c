/* Orbit: source -> x86-64 machine code, no LLVM, no external assembler.
   orbit run file.orb [args]     compile in memory and execute
   orbit build file.orb -o out   write a standalone Linux ELF (no libc)
   --force                       report broken statements, skip them, keep compiling
   The compiler itself uses no libc and is linked at a fixed address (see the Makefile),
   so that `build` can copy it into programs that rewrite themselves: SELF_REWRITE.md. */
#include <stdint.h>
#include <stddef.h>
#include <stdarg.h>

/* ---------- system calls and the few C library functions the compiler needs ---------- */
static long sys(long nr, long a, long b, long c, long d, long e, long f) {
    register long r10 asm("r10") = d, r8 asm("r8") = e, r9 asm("r9") = f; long r;
    asm volatile("syscall" : "=a"(r) : "a"(nr), "D"(a), "S"(b), "d"(c), "r"(r10), "r"(r8), "r"(r9) : "rcx", "r11", "memory");
    return r;                                                 /* a negative error number, or the result */
}
enum { SYS_read, SYS_write, SYS_open, SYS_close, SYS_fstat=5, SYS_mmap=9, SYS_mprotect, SYS_munmap,
       SYS_access=21, SYS_dup2=33, SYS_nanosleep=35, SYS_getpid=39,
       SYS_clone=56, SYS_exit=60, SYS_wait4=61, SYS_kill=62, SYS_fsync=74, SYS_getcwd=79, SYS_rename=82, SYS_unlink=87,
       SYS_readlink=89, SYS_fchmod=91, SYS_fchown=93, SYS_getppid=110, SYS_prctl=157, SYS_time=228, SYS_exit_group=231,
       SYS_linkat=265, SYS_prlimit=302, SYS_getrandom=318, SYS_close_range=436 };
#define S1(nr,a)       sys(nr,(long)(a),0,0,0,0,0)
#define S3(nr,a,b,c)   sys(nr,(long)(a),(long)(b),(long)(c),0,0,0)
#define S4(nr,a,b,c,d) sys(nr,(long)(a),(long)(b),(long)(c),(long)(d),0,0)
__attribute__((noreturn)) static void quit(int status) { for (;;) S1(SYS_exit_group, status); }

/* the compiler may call these four by itself, so they keep their C names */
#ifdef __clang__
#define PLAIN __attribute__((used))
#else
#define PLAIN __attribute__((used, optimize("no-tree-loop-distribute-patterns")))   /* or gcc turns the loop into a call to itself */
#endif
PLAIN void *memcpy(void *d, const void *s, size_t n) { void *r = d; asm volatile("rep movsb" : "+D"(d), "+S"(s), "+c"(n) :: "memory"); return r; }
PLAIN void *memset(void *d, int c, size_t n)         { void *r = d; asm volatile("rep stosb" : "+D"(d), "+c"(n) : "a"(c) : "memory"); return r; }
PLAIN int memcmp(const void *a, const void *b, size_t n) { const uint8_t *x = a, *y = b; for (; n; n--, x++, y++) if (*x != *y) return *x - *y; return 0; }
PLAIN size_t strlen(const char *s) { size_t n = 0; while (s[n]) n++; return n; }
#define memcpy(...) __builtin_memcpy(__VA_ARGS__)             /* fixed small sizes become plain moves */
#define strlen(s) __builtin_strlen(s)
static int same(const char *a, const char *b, int n) { for (int i=0;i<n;i++) if (a[i]!=b[i]) return 0; return 1; }

/* only %d %s %.*s; always ends with a zero byte; returns the length */
static int vsnprintf(char *out, size_t cap, const char *f, va_list ap) {
    size_t n = 0;
    #define OUT(c) do { char c_ = (c); if (n+1<cap) out[n++] = c_; } while (0)
    for (; *f; f++) {
        if (*f!='%') { OUT(*f); continue; }
        if (*++f=='d') {
            long v = va_arg(ap,int); char t[24]; int k = 0; if (v<0) { OUT('-'); v = -v; }
            do t[k++] = '0'+v%10; while (v/=10);
            while (k) OUT(t[--k]);
        } else {
            int max = 1<<30; if (*f=='.') { max = va_arg(ap,int); f += 2; }
            const char *s = va_arg(ap,const char*); for (int i=0;i<max && s[i];i++) OUT(s[i]);
        }
    }
    out[n] = 0; return n;
}
static int snprintf(char *out, size_t cap, const char *f, ...) { va_list ap; va_start(ap,f); int n = vsnprintf(out,cap,f,ap); va_end(ap); return n; }
static void complain(const char *f, ...) {                    /* to stderr */
    char m[1400]; va_list ap; va_start(ap,f); int n = vsnprintf(m,sizeof m,f,ap); va_end(ap); S3(SYS_write,2,m,n);
}

/* Everything lives at a fixed address below 2 GB, the same in `run` and in a built binary,
   so code and tables can be written to a file as they are and used where they were. */
#define CODE_BASE 0x10000000UL                                /* machine code */
#define CODE_CAP  (512UL<<20)
#define TAB_BASE  0x40000000UL                                /* one 8-byte slot per function or global variable */
#define LIT_BASE  0x42000000UL                                /* string constants; the compiler itself is at 0x41000000 */
#define LIT_CAP   (206UL<<20)
#define STACK_TOP 0x50000000UL                                /* the compiler's own stack */
#define STACK_CAP (16UL<<20)
#define FNS_BASE  0x50000000UL
#define STR_BASE  0x54000000UL
#define CONST_BASE 0x54800000UL
#define HASH_BASE 0x55000000UL
#define UNDO_BASE 0x56000000UL
#define TEXT_BASE 0x5c000000UL                                /* every piece of source the program is made of */
#define TEXT_CAP  (560UL<<20)
#define MAXFN     (1<<19)
#define MAXPLACES (1<<20)                                     /* for the names of functions and constants */
#define MAXVAR    256
#define MAXARG    32
#define MAXCONST  (1<<16)
#define HEADER    0x400                                       /* room for the ELF header in front of the code */

static uint8_t *const code = (uint8_t*)CODE_BASE; static size_t len;
static uint64_t *const tab = (uint64_t*)TAB_BASE;
static size_t nlit, ntext;                                    /* bytes used at LIT_BASE and TEXT_BASE */

/* value types: 0 = 64-bit integer, 1 = 64-bit float, 2 = string, 3+k = pointer to struct k.
   A string is the address of its bytes: the length is in the 8 bytes before them, a zero byte follows. */
enum { INT, FLOAT, STR, STRUCT };
typedef struct {
    const char *name, *text;                                  /* text: the current source, "fn name(...) {...}" */
    int nlen, tlen, arity, defined, line, home, hlen;         /* home, hlen: where the first unit defines it, from TEXT_BASE */
    int16_t rty, pty[MAXARG]; uint8_t lib, builtin, fixed;    /* lib: belongs to the library, not to the program;
                                                                 fixed, for a global variable: the program declares its type */
} Fn;
enum { GLOBAL = 2 };                                          /* `defined` of a global variable: its slot holds the value */
#define MAXSTRUCT 4096
typedef struct { const char *name, *text; int nlen, tlen, n, done; struct { const char *s; int n, ty; } f[MAXARG]; } Struct;
static Struct *const structs = (Struct*)STR_BASE; static int nstruct;
static Fn *const fns = (Fn*)FNS_BASE; static int nfn;         /* slots 0 and 1 hold the heap cells, 2 where print goes, 3 the command line */
enum { SINK = 2, ARGS = 3, GUARD = 4, CRASH = 5, ARMED = 6, FIRSTFN = 7 };
typedef struct { const char *name, *text; int nlen, tlen, ty, line; int64_t v; } Const;   /* text: "NAME = value" */
static Const *const consts = (Const*)CONST_BASE; static int nconst;
static int *const hmap = (int*)HASH_BASE;                     /* open addressing: slot+1 of a function, or -1-k for constant k */
_Static_assert(MAXFN*sizeof(Fn) <= STR_BASE-FNS_BASE && MAXSTRUCT*sizeof(Struct) <= CONST_BASE-STR_BASE && MAXCONST*sizeof(Const) <= HASH_BASE-CONST_BASE, "tables overlap");

static const char *src; static int line = 1, errline = 1, prevline = 1;
static int force, problems, lib, quiet, first;                /* first: compiling the program itself, not a rewrite */
static int carries, uses_args;                                /* the program needs the compiler, or the command line, while it runs */
static void **recover;                                        /* where die() goes; NULL ends the process */
static char msg[1024]; static int errcode;                    /* the last error, for the program that caused it */
/* error codes a running program sees; the message says the rest */
enum { E_SYNTAX = 1, E_TYPE, E_CHANGED, E_UNDEFINED, E_LIMIT, E_WRONG, E_CRASH, E_SLOW, E_SYSTEM };
static int kind_of(const char *fmt) {
    static const struct { const char *has; int code; } k[] = {
        {"too many",E_LIMIT}, {"too large",E_LIMIT}, {"too deep",E_LIMIT},
        {"different argument count",E_CHANGED}, {"another value",E_CHANGED}, {"written in C",E_CHANGED}, {"other types",E_CHANGED}, {"already exists",E_CHANGED}, {"already defined",E_CHANGED}, {"is fixed",E_CHANGED}, {"is built in",E_CHANGED},
        {"never defined",E_UNDEFINED}, {"unknown variable",E_UNDEFINED}, {"unknown type",E_UNDEFINED}, {"no field",E_UNDEFINED},
        {"needs a",E_TYPE}, {"needs integers",E_TYPE}, {"needs numbers",E_TYPE}, {"not a number",E_TYPE}, {"different struct",E_TYPE}, {"takes ",E_TYPE},
        {"uses types",E_TYPE}, {"holds ",E_TYPE},
    };
    for (size_t i=0;i<sizeof k/sizeof *k;i++) for (const char *p=fmt;*p;p++) if (same(p,k[i].has,strlen(k[i].has))) return k[i].code;
    return E_SYNTAX;
}
static void report(const char *fmt, va_list ap) {
    int n = snprintf(msg, sizeof msg, "line %d: ", errline); vsnprintf(msg+n, sizeof msg-n, fmt, ap);
}
static void show(void) { if (!quiet) { complain("orbit: %s\n", msg); problems++; } }
static void warn(const char *fmt, ...) { va_list ap; va_start(ap, fmt); report(fmt, ap); va_end(ap); show(); }
__attribute__((noreturn)) static void die(const char *fmt, ...) {   /* whoever catches it decides whether to show() */
    errcode = kind_of(fmt); if (errcode==E_TYPE || errcode==E_CHANGED) errline = prevline;   /* it is about what has just been read, not about what comes next */
    va_list ap; va_start(ap, fmt); report(fmt, ap); va_end(ap);
    if (recover) __builtin_longjmp(recover, 1);
    show(); quit(1);
}

static void room(void) { if ((uintptr_t)__builtin_frame_address(0) < STACK_TOP-STACK_CAP+0x10000) die("nested too deeply"); }

/* ---------- lexer ---------- */
enum { T_EOF, T_NUM, T_FLT, T_STR, T_ID, T_OP, T_GLO,
       K_FN, K_IF, K_ELSE, K_WHILE, K_RET, K_PRINT, K_REWRITE,
       K_SYS, K_ALLOC, K_PEEK8, K_POKE8, K_PEEK, K_POKE,
       K_STRUCT, K_FLOAT, K_INT, K_STR, K_TRY, K_WITHIN, K_FIXED, K_CONST, K_CORE };
static const struct { const char *sym, *word; int tok; } kw[] = {
    {"函","fn",K_FN}, {"若","if",K_IF}, {"否","else",K_ELSE}, {"当","while",K_WHILE},
    {"返","ret",K_RET}, {"印","pt",K_PRINT}, {"改","rewrite",K_REWRITE},
    {"系","sys",K_SYS}, {"内","alloc",K_ALLOC}, {"取","peek8",K_PEEK8},
    {"存","poke8",K_POKE8}, {"读","peek",K_PEEK}, {"写","poke",K_POKE},
    {"型","struct",K_STRUCT}, {"浮","float",K_FLOAT}, {"整","int",K_INT},
    {"文","str",K_STR}, {"试","try",K_TRY}, {"限","within",K_WITHIN}, {"固","fixed",K_FIXED},
    {"恒","const",K_CONST}, {"核","core",K_CORE},
    /* built-in functions: the symbol is another spelling of the name */
    {"长","len",T_ID}, {"段","cut",T_ID}, {"寻","find",T_ID}, {"址","addr",T_ID},
    {"源","source",T_ID}, {"误","why",T_ID}, {"保","save",T_ID}, {"码","codesize",T_ID},
    {"参","arg",T_ID}, {"串","str_at",T_ID}, {"撤","undo",T_ID}, {"护","safe",T_ID}, {"崩","crash",T_ID},
};
enum { NKW = sizeof kw/sizeof *kw };
static uint8_t kwfind[256];                                   /* hash of a keyword -> its index+1 */
static int kwhash(const char *s, int n) { return ((uint8_t)s[0]*7 + (uint8_t)s[1]*31 + (uint8_t)s[n-1]*3 + n) & 255; }
static void keywords(void) {
    for (int i=0;i<NKW;i++) for (int form=0;form<2;form++) {
        const char *w = form ? kw[i].word : kw[i].sym; if (form && kw[i].tok==T_ID) continue;
        int h = kwhash(w,strlen(w)); while (kwfind[h]) h = (h+1)&255;
        kwfind[h] = i+1;
    }
}
static int keyword(const char *s, int n) {                    /* index in kw, or -1 */
    for (int h=kwhash(s,n); kwfind[h]; h=(h+1)&255) {
        const char *w = (uint8_t)*s>=0x80 ? kw[kwfind[h]-1].sym : kw[kwfind[h]-1].word;
        if (same(w,s,n) && !w[n]) return kwfind[h]-1;
    }
    return -1;
}
typedef struct { int t; int64_t num; double flt; const char *s; int n; } Token;
static Token tk;

static int isid(char c) { return c=='_' || (c>='a'&&c<='z') || (c>='A'&&c<='Z') || (c>='0'&&c<='9'); }
static int isdigit(char c) { return c>='0' && c<='9'; }

/* decimal text -> the nearest double, exactly: small cases with one exact division or
   multiplication, the rest bit by bit with big integers of 32-bit limbs */
enum { LIMBS = 180 };
typedef struct { int n; uint32_t w[LIMBS]; } Big;
static void big_mul(Big *b, uint32_t m, uint32_t add) {
    uint64_t c = add; for (int i=0;i<b->n;i++) { c += (uint64_t)b->w[i]*m; b->w[i] = c; c >>= 32; }
    if (c && b->n<LIMBS) b->w[b->n++] = c;
}
static int big_bits(const Big *b) { return b->n ? 32*b->n - __builtin_clz(b->w[b->n-1]) : 0; }
static void big_shl(Big *b, int s) { while (s>=31) { big_mul(b,1u<<31,0); s -= 31; } if (s>0) big_mul(b,1u<<s,0); }
static int big_ge(const Big *a, const Big *b) {
    if (a->n!=b->n) return a->n>b->n;
    for (int i=a->n-1;i>=0;i--) if (a->w[i]!=b->w[i]) return a->w[i]>b->w[i];
    return 1;
}
static void big_sub(Big *a, const Big *b) {                   /* a -= b, for a >= b */
    int64_t c = 0; for (int i=0;i<a->n;i++) { c += (int64_t)a->w[i] - (i<b->n ? b->w[i] : 0); a->w[i] = c; c >>= 32; }
    while (a->n && !a->w[a->n-1]) a->n--;
}
static double decimal(const char *s, const char **end) {
    static Big a, b; uint64_t m = 0; int digits = 0, e = 0, dot = 0, any = 0;
    a.n = b.n = 0;
    for (;; s++) {
        if (*s=='.' && !dot) { dot = 1; continue; }
        if (!isdigit(*s)) break;
        any |= *s-'0';
        if (digits<800) { big_mul(&a,10,*s-'0'); if (any && ++digits<=19) m = m*10 + (*s-'0'); e -= dot; } else e += !dot;
    }
    if ((*s=='e' || *s=='E') && (isdigit(s[1]) || ((s[1]=='-'||s[1]=='+') && isdigit(s[2])))) {
        int neg = s[1]=='-', x = 0; s += isdigit(s[1]) ? 1 : 2;
        for (; isdigit(*s); s++) if (x<100000) x = x*10 + (*s-'0');
        e += neg ? -x : x;
    }
    *end = s;
    if (!any) return 0;
    if (digits<=19 && m <= 1UL<<53 && e>=-22 && e<=22) {      /* both numbers are exact, so one operation rounds correctly */
        double p = 1; for (int i=e<0?-e:e;i>0;i--) p *= 10;
        return e<0 ? (double)m/p : (double)m*p;
    }
    if (e+digits > 310) return __builtin_inf();
    if (e+digits < -330) return 0;
    b.n = 1; b.w[0] = 1;
    for (int i=0;i<e;i++) big_mul(&a,10,0);
    for (int i=0;i<-e;i++) big_mul(&b,10,0);                  /* value = a/b */
    int x = big_bits(&a) - big_bits(&b);                      /* scale so that 1 <= a/b < 2, value = a/b * 2^x */
    big_shl(x<0 ? &a : &b, x<0 ? -x : x);
    if (!big_ge(&a,&b)) { big_shl(&a,1); x--; }
    int bits = x < -1022 ? 53-(-1022-x) : 53; uint64_t q = 0; /* fewer bits for tiny (subnormal) numbers */
    if (bits<0) return 0;
    for (int i=0;i<bits;i++) { q <<= 1; if (big_ge(&a,&b)) { big_sub(&a,&b); q |= 1; } big_shl(&a,1); }
    if (big_ge(&a,&b)) { big_sub(&a,&b); if (a.n || (q&1)) q++; }   /* round half to even */
    if (x < -1022) x = -1022;
    if (q>>53) { q >>= 1; x++; }
    if (x > 1023) return __builtin_inf();
    union { uint64_t u; double d; } r = { q>>52 ? (q & ~(1UL<<52)) | (uint64_t)(x+1023)<<52 : q };
    return r.d;
}
static int hex(char c) { return isdigit(c) ? c-'0' : (c|32)>='a' && (c|32)<='f' ? (c|32)-'a'+10 : -1; }
static int character(const char **p, const char *end) {       /* one character of a string, or what a backslash stands for */
    const char *s = *p; int c = (uint8_t)*s++;
    if (c=='\\' && s<end && *s) {
        c = (uint8_t)*s++;
        if (c=='x' && s+1<end && hex(s[0])>=0 && hex(s[1])>=0) { c = hex(s[0])<<4 | hex(s[1]); s += 2; }
        else c = c=='n' ? '\n' : c=='t' ? '\t' : c;
    }
    *p = s; return c;
}
static const char *quoted(const char *s, int *c) {            /* 'a' at s: what is behind it, and the code of the character; NULL if it is not that */
    const char *p = s+1; if (!*p || *p=='\n' || *p=='\'' || (*p=='\\' && p[1]=='\n')) return NULL;
    *c = character(&p,p+4); return *p=='\'' ? p+1 : NULL;
}
/* 123, 0x7b, 0173 like in C; too big a number becomes the biggest one */
static void number(void) {
    int base = 10, d; uint64_t v = 0, over = 0; const char *p = src;
    if (*p=='0') { base = 8; if ((p[1]|32)=='x' && (isdigit(p[2]) || ((p[2]|32)>='a' && (p[2]|32)<='f'))) { base = 16; p += 2; } }
    for (;;p++) {
        d = isdigit(*p) ? *p-'0' : (*p|32)>='a' && (*p|32)<='f' ? (*p|32)-'a'+10 : 99;
        if (d>=base) break;
        over |= __builtin_mul_overflow(v,base,&v); over |= __builtin_add_overflow(v,d,&v);
    }
    tk.num = over ? -1 : (int64_t)v; tk.t = T_NUM;
    if (base!=16) {
        const char *q = src; while (isdigit(*q)) q++;         /* 0.5 and 08.5 are decimal */
        if (*q=='.' && isdigit(q[1])) { tk.flt = decimal(src,&p); tk.t = T_FLT; }
    }
    src = p;
}
static void next(void) {
    prevline = errline;
again:
    for (;;) {
        if (*src=='\n') { line++; src++; }
        else if (*src==' '||*src=='\t'||*src=='\r'||*src==';') src++;
        else if (*src=='#') while (*src && *src!='\n') src++;
        else break;
    }
    tk.s = src;
    errline = line;
    if (!*src) { tk.t = T_EOF; tk.n = 0; return; }
    if (isdigit(*src)) number();
    else if (*src=='"') {
        const char *p = ++src;
        for (;*p && *p!='"';p++) { if (*p=='\\' && p[1]) p++; if (*p=='\n') line++; }
        if (!*p) {
            if (!force) die("unterminated string");
            line = errline; for (p = src; *p && *p!='\n'; p++) ;
            warn("repaired: closed the string at the end of the line");
            tk.t = T_STR; tk.s = src; tk.n = p-src; src = p; return;
        }
        tk.t = T_STR; tk.s = src; tk.n = p-src; src = p+1; return;
    } else if (*src=='\'') {                                  /* 'a': the code of a character */
        int c; const char *p = quoted(src,&c);
        if (p) { tk.num = c; tk.t = T_NUM; src = p; }
        else if (!force) die("expected one character between quotes, like 'a'");
        else { warn("repaired: ignored a quote"); src++; goto again; }
    } else if (isid(*src)) {
        while (isid(*src)) src++;
        tk.n = src-tk.s; tk.t = T_ID;
        int k = tk.n>1 && tk.n<8 ? keyword(tk.s,tk.n) : -1; if (k>=0) tk.t = kw[k].tok;
        return;
    } else if ((unsigned char)*src >= 0x80) {
        int k = src[1] && src[2] ? keyword(src,3) : -1;
        if (k>=0) { tk.t = kw[k].tok; tk.n = 3; src += 3; if (tk.t==T_ID) { tk.s = kw[k].word; tk.n = strlen(tk.s); } return; }
        if (!force) die("unknown symbol");
        warn("repaired: ignored an unknown symbol");
        do src++; while (((unsigned char)*src & 0xc0) == 0x80);
        goto again;
    } else if (*src=='$' && isid(src[1])) {                   /* $name: a global variable */
        src++; while (isid(*src)) src++;
        tk.t = T_GLO;
    } else {
        static const char two[][3] = {"==","!=","<=",">=","&&","||","<<",">>","->"};
        tk.t = T_OP; char c = src[1];
        if (c=='=' || c=='&' || c=='|' || c=='<' || c=='>')
            for (int i=0;i<9;i++) if (src[0]==two[i][0]&&c==two[i][1]) { src+=2; tk.n=2; return; }
        src++;
    }
    tk.n = src-tk.s;
}
static int isop(const char *o) { return tk.t==T_OP && o[0]==tk.s[0] && (tk.n==1 ? !o[1] : o[1]==tk.s[1]); }
static int eat(const char *o) { if (isop(o)) { next(); return 1; } return 0; }
static void want(const char *o) {
    if (eat(o)) return;
    /* --force: a closer missing at the end of a line has one obvious place to go */
    if (force && (*o==')' || *o==']') && (tk.t==T_EOF || errline>prevline || isop("{") || isop("}"))) {
        int at = errline; errline = prevline; warn("repaired: added '%s'", o); errline = at; return;
    }
    die("expected '%s'", o);
}

/* ---------- emitter ---------- */
static void eb(int b) { if (len >= CODE_CAP-64) die("program too large"); code[len++] = b; }
static void emit(const char *b, int n) {
    if (len+n >= CODE_CAP-64) die("program too large");
    uint8_t *d = code+len; len += n;
    if (n>=8) { for (int i=0;i+8<=n;i+=8) memcpy(d+i,b+i,8); memcpy(d+n-8,b+n-8,8); }
    else for (int i=0;i<n;i++) d[i] = b[i];
}
#define E(s) emit(s, sizeof(s)-1)
static void e32(uint32_t v) { emit((char*)&v, 4); }
static void e64(uint64_t v) { emit((char*)&v, 8); }
static size_t jmp32(const char *op, int n) { emit(op,n); size_t at = len; e32(0); return at; }
static void patch(size_t at, size_t to) { int32_t r = (int32_t)(to - (at+4)); memcpy(code+at,&r,4); }
static void movimm(int64_t v) {
    if (v >= 0 && v <= 0x7fffffff) { eb(0xb8); e32(v); }   /* mov eax, imm32 */
    else { E("\x48\xb8"); e64(v); }                        /* mov rax, imm64 */
}

/* ---------- runtime routines, emitted as machine code ---------- */
static size_t rt_int, rt_str, rt_flt, rt_alloc, rt_ccall, rt_keep, rt_pstr, rt_istr, rt_fstr, rt_guard;
static void sink(size_t to) { E("\x48\xc7\x04\x25"); e32(TAB_BASE+8*SINK); e32(CODE_BASE+to); }   /* mov qword [slot],imm32 */
static void unguard(void) { E("\x48\xc7\x04\x25"); e32(TAB_BASE+8*GUARD); e32(0); }   /* mov qword [guard],0 */
static void runtime(void) {
    /* rt_str: rsi=ptr, rdx=len -> write(1, ...) */
    rt_str = len;
    E("\xbf\x01\0\0\0\xb8\x01\0\0\0\x0f\x05\xc3");
    /* rt_int: rax=value -> print signed decimal */
    rt_int = len;
    E("\x48\x83\xec\x28"                 /* sub rsp,40 */
      "\x48\x8d\x74\x24\x20"             /* lea rsi,[rsp+32] */
      "\x49\x89\xc0"                     /* mov r8,rax */
      "\x48\x85\xc0\x79\x03\x48\xf7\xd8" /* if neg: neg rax */
      "\xb9\x0a\0\0\0"                   /* mov ecx,10 */
      "\x31\xd2\x48\xf7\xf1"             /* L: xor edx,edx; div rcx */
      "\x80\xc2\x30\x48\xff\xce\x88\x16" /* add dl,'0'; dec rsi; mov [rsi],dl */
      "\x48\x85\xc0\x75\xee"             /* test rax,rax; jnz L */
      "\x4d\x85\xc0\x79\x06\x48\xff\xce\xc6\x06\x2d" /* if neg: '-' */
      "\x48\x8d\x54\x24\x20\x48\x29\xf2");/* rdx = end - rsi */
    E("\xff\x14\x25"); e32(TAB_BASE+8*SINK);                 /* call [sink]: rt_str, or rt_keep inside str(x) */
    E("\x48\x83\xc4\x28\xc3");
    /* rt_flt: xmm0=value -> print with 6 decimals */
    rt_flt = len;
    E(
      "\x48\x83\xec\x48\x48\x8d\x74\x24\x40\x66\x49\x0f\x7e\xc2\x4c\x89"
      "\xd0\x48\x01\xc0\x48\xb9\x00\x00\x00\x00\x00\x00\xe0\xff\x48\x39"
      "\xc8\x72\x21\xb8\x69\x6e\x66\x00\x74\x08\xb8\x6e\x61\x6e\x00\x45"
      "\x31\xd2\x48\x83\xee\x03\x66\x89\x06\xc1\xe8\x10\x88\x46\x02\xe9"
      "\xcc\x00\x00\x00\x48\xd1\xe8\x66\x48\x0f\x6e\xc0\x45\x31\xdb\xb9"
      "\x0a\x00\x00\x00\xf2\x48\x0f\x2a\xd1\x48\xb8\x00\x00\x64\xa7\xb3"
      "\xb6\xe0\x0d\xf2\x48\x0f\x2a\xc8\x66\x0f\x2e\xc1\x72\x09\xf2\x0f"
      "\x5e\xc2\x41\xff\xc3\xeb\xf1\xf2\x48\x0f\x2c\xc0\xf2\x48\x0f\x2a"
      "\xc8\x66\x0f\x28\xd8\xf2\x0f\x5c\xd9\xb9\x40\x42\x0f\x00\xf2\x48"
      "\x0f\x2a\xe1\xf2\x0f\x59\xdc\xf2\x48\x0f\x2d\xd3\x48\x39\xca\x7c"
      "\x06\x48\x29\xca\x48\xff\xc0\x49\x89\xc0\x45\x85\xdb\x74\x26\x44"
      "\x89\xd8\x49\x89\xd1\xb9\x0a\x00\x00\x00\x31\xd2\x48\xf7\xf1\x80"
      "\xc2\x30\x48\xff\xce\x88\x16\x48\x85\xc0\x75\xee\x48\xff\xce\xc6"
      "\x06\x65\x4c\x89\xca\x48\x89\xd0\x41\xb9\x06\x00\x00\x00\xb9\x0a"
      "\x00\x00\x00\x31\xd2\x48\xf7\xf1\x80\xc2\x30\x48\xff\xce\x88\x16"
      "\x41\xff\xc9\x75\xee\x48\xff\xce\xc6\x06\x2e\x4c\x89\xc0\x31\xd2"
      "\x48\xf7\xf1\x80\xc2\x30\x48\xff\xce\x88\x16\x48\x85\xc0\x75\xee"
      "\x4d\x85\xd2\x79\x06\x48\xff\xce\xc6\x06\x2d\x48\x8d\x54\x24\x40"
      "\x48\x29\xf2");
    E("\xff\x14\x25"); e32(TAB_BASE+8*SINK);
    E("\x48\x83\xc4\x48\xc3");
    /* rt_alloc: rax=bytes -> rax=zeroed memory; bump allocator over 1 MB mmaps */
    rt_alloc = len;
    E(
      "\x48\x83\xc0\x07\x48\x83\xe0\xf8\x78\x6c\x48\x8b\x0c\x25\x00\x00"
      "\x00\x40\x48\x8d\x14\x01\x48\x3b\x14\x25\x08\x00\x00\x40\x77\x0c"
      "\x48\x89\x14\x25\x00\x00\x00\x40\x48\x89\xc8\xc3\x50\x48\x8d\xb0"
      "\x00\x00\x10\x00\x56\x31\xff\xba\x03\x00\x00\x00\x41\xba\x22\x00"
      "\x00\x00\x49\xc7\xc0\xff\xff\xff\xff\x45\x31\xc9\xb8\x09\x00\x00"
      "\x00\x0f\x05\x5e\x59\x48\x3d\x00\xf0\xff\xff\x77\x19\x48\x8d\x14"
      "\x30\x48\x89\x14\x25\x08\x00\x00\x40\x48\x8d\x14\x08\x48\x89\x14"
      "\x25\x00\x00\x00\x40\xc3\xbf\x46\x00\x00\x00\xb8\x3c\x00\x00\x00"
      "\x0f\x05");
    /* rt_keep: rsi=ptr, rdx=len -> rax=new string holding a copy */
    rt_keep = len;
    E("\x48\x85\xd2\x79\x02\x31\xd2"                       /* test rdx,rdx; jns +2; xor edx,edx */
      "\x56\x52\x48\x8d\x42\x09");                         /* push rsi; push rdx; lea rax,[rdx+9] */
    patch(jmp32("\xe8",1), rt_alloc);
    E("\x59\x5e\x48\x89\x08\x48\x8d\x78\x08"                /* pop rcx; pop rsi; mov [rax],rcx; lea rdi,[rax+8] */
      "\x48\x89\xf8\xf3\xa4\xc3");                           /* mov rax,rdi; rep movsb; ret (memory is zeroed: a 0 follows) */
    /* rt_pstr: rax=string -> print it */
    rt_pstr = len;
    E("\x48\x85\xc0\x74\x0c\x48\x89\xc6\x48\x8b\x50\xf8");   /* test rax,rax; jz ret; mov rsi,rax; mov rdx,[rax-8] */
    patch(jmp32("\xe9",1), rt_str); eb(0xc3);
    /* rt_istr, rt_fstr: number in rax / xmm0 -> string in rax, spelled the way print spells it */
    rt_istr = len; sink(rt_keep); patch(jmp32("\xe8",1), rt_int); sink(rt_str); eb(0xc3);
    rt_fstr = len; sink(rt_keep); patch(jmp32("\xe8",1), rt_flt); sink(rt_str); eb(0xc3);
    tab[SINK] = CODE_BASE+rt_str;
    /* rt_guard: rax=where to go on if what follows crashes. Leaves a frame on the stack for safe():
       the frame before it, rax, rbp, r15-r12, rbx, xmm8-xmm13. The first time it also gets a stack for
       signals and sets a handler for the four that a crash sends. The handler goes back to the latest
       frame; without one, and if somebody else sent the signal, the program ends as it always would.
       The bytes know the slots GUARD, CRASH and ARMED by their addresses. */
    rt_guard = len;
    E(
      "\x59\x48\x83\xec\x30\xf2\x44\x0f\x11\x04\x24\xf2\x44\x0f\x11\x4c"
      "\x24\x08\xf2\x44\x0f\x11\x54\x24\x10\xf2\x44\x0f\x11\x5c\x24\x18"
      "\xf2\x44\x0f\x11\x64\x24\x20\xf2\x44\x0f\x11\x6c\x24\x28\x53\x41"
      "\x54\x41\x55\x41\x56\x41\x57\x55\x50\xff\x34\x25\x20\x00\x00\x40"
      "\x48\x89\x24\x25\x20\x00\x00\x40\x48\xc7\x04\x25\x28\x00\x00\x40"
      "\x00\x00\x00\x00\x51\x48\x83\x3c\x25\x30\x00\x00\x40\x00\x74\x01"
      "\xc3\x48\xc7\x04\x25\x30\x00\x00\x40\x01\x00\x00\x00\xb8\x00\x00"
      "\x01\x00");
    patch(jmp32("\xe8",1), rt_alloc);
    E(
      "\x68\x00\x00\x01\x00\x6a\x00\x50\x48\x89\xe7\x31\xf6\xb8\x83\x00"
      "\x00\x00\x0f\x05\x6a\x00\x48\x8d\x05\xaa\x00\x00\x00\x50\x68\x04"
      "\x00\x00\x4c\x48\x8d\x05\x28\x00\x00\x00\x50\x41\xb8\x04\x07\x08"
      "\x0b\x41\x0f\xb6\xf8\x48\x89\xe6\x31\xd2\x41\xba\x08\x00\x00\x00"
      "\xb8\x0d\x00\x00\x00\x0f\x05\x41\xc1\xe8\x08\x75\xe4\x48\x83\xc4"
      "\x38\xc3\x48\x8b\x04\x25\x20\x00\x00\x40\x48\x85\xc0\x74\x31\x83"
      "\x7e\x08\x00\x7e\x2b\x48\x89\x82\xa0\x00\x00\x00\x48\x8d\x05\x5b"
      "\x00\x00\x00\x48\x89\x82\xa8\x00\x00\x00\x48\xc7\x82\xb0\x00\x00"
      "\x00\x02\x02\x00\x00\x89\xff\x48\x89\x3c\x25\x28\x00\x00\x40\xc3"
      "\x57\x56\x31\xd2\x52\x52\x52\x52\x48\x89\xe6\x41\xba\x08\x00\x00"
      "\x00\xb8\x0d\x00\x00\x00\x0f\x05\x48\x83\xc4\x20\x5e\x5f\x83\x7e"
      "\x08\x00\x7f\x12\x89\xfe\xb8\x27\x00\x00\x00\x0f\x05\x89\xc7\xb8"
      "\x3e\x00\x00\x00\x0f\x05\xc3\xb8\x0f\x00\x00\x00\x0f\x05\x8f\x04"
      "\x25\x20\x00\x00\x40\x58\x5d\x41\x5f\x41\x5e\x41\x5d\x41\x5c\x5b"
      "\xf2\x44\x0f\x10\x04\x24\xf2\x44\x0f\x10\x4c\x24\x08\xf2\x44\x0f"
      "\x10\x54\x24\x10\xf2\x44\x0f\x10\x5c\x24\x18\xf2\x44\x0f\x10\x64"
      "\x24\x20\xf2\x44\x0f\x10\x6c\x24\x28\x48\x83\xc4\x30\xff\xe0");
    /* rt_ccall: call the C function in rcx(rdi, rsi, rdx) on the compiler's own stack. C may change
       xmm8-xmm13, which Orbit code relies on. The two pushes are for orbit.orb, which has the same routine.
       A crash in there is not one that safe() can deal with. */
    rt_ccall = len;
    E("\x55\x48\x89\xe5\x48\x83\xec\x30"                     /* push rbp; mov rbp,rsp; sub rsp,48 */
      "\xf2\x44\x0f\x11\x45\xd0\xf2\x44\x0f\x11\x4d\xd8\xf2\x44\x0f\x11\x55\xe0"
      "\xf2\x44\x0f\x11\x5d\xe8\xf2\x44\x0f\x11\x65\xf0\xf2\x44\x0f\x11\x6d\xf8"
      "\xff\x34\x25"); e32(TAB_BASE+8*GUARD); unguard(); eb(0xbc); e32(STACK_TOP);     /* push qword [guard]; mov esp,imm32 */
    E("\xff\x75\x18\xff\x75\x10\xff\xd1"                     /* push [rbp+24]; push [rbp+16]; call rcx */
      "\xf2\x44\x0f\x10\x45\xd0\xf2\x44\x0f\x10\x4d\xd8\xf2\x44\x0f\x10\x55\xe0"
      "\xf2\x44\x0f\x10\x5d\xe8\xf2\x44\x0f\x10\x65\xf0\xf2\x44\x0f\x10\x6d\xf8"
      "\x48\x8b\x4d\xc8\x48\x89\x0c\x25"); e32(TAB_BASE+8*GUARD); E("\xc9\xc3");      /* mov rcx,[rbp-56]; mov [guard],rcx; leave; ret */
}

/* ---------- symbols ---------- */
/* hmap begins small, so that a small program touches only a few pages of it. */
static int places;                                            /* in use, a power of 2; 1 if it is empty */
static int next_place(int i) { return (i+1) & (places-1); }
static int hash(const char *s, int n) { uint32_t h = 2166136261u; for (int i=0;i<n;i++) h = (h^(uint8_t)s[i])*16777619u; return h & (places-1); }
static int first_place(int id) { return id>0 ? hash(fns[id-1].name,fns[id-1].nlen) : hash(consts[-1-id].name,consts[-1-id].nlen); }
static void take_place(int id) { int i = first_place(id); while (hmap[i]) i = next_place(i); hmap[i] = id; }
static void enter_all(void) {
    memset(hmap,0,places*sizeof *hmap); places = 1<<12; while (places<MAXPLACES && nfn+nconst > places/4) places <<= 4;
    for (int f=FIRSTFN;f<nfn;f++) take_place(f+1);
    for (int c=0;c<nconst;c++) take_place(-1-c);
}
static void enter(int id) { if (places<MAXPLACES && nfn+nconst > places/4) enter_all(); else take_place(id); }
static void leave(int id) {
    int i = first_place(id); while (hmap[i]!=id) i = next_place(i);
    hmap[i] = 0;
    for (i=next_place(i);hmap[i];i=next_place(i)) { id = hmap[i]; hmap[i] = 0; take_place(id); }   /* the next ones may have wanted this place */
}
static int fn_find(const char *s, int n) {                    /* functions, and global variables as "$name"; -1 if unknown */
    for (int i=hash(s,n);hmap[i];i=next_place(i)) if (hmap[i]>0) {
        Fn *f = &fns[hmap[i]-1];
        if (f->nlen==n && (f->lib==lib || f->builtin) && same(f->name,s,n)) return hmap[i]-1;
    }
    return -1;
}
static int const_find(const char *s, int n) {
    for (int i=hash(s,n);hmap[i];i=next_place(i)) if (hmap[i]<0) {
        Const *c = &consts[-1-hmap[i]]; if (c->nlen==n && same(c->name,s,n)) return -1-hmap[i];
    }
    return -1;
}
static int fn_slot(const char *s, int n) {                    /* names point into the source, which is kept */
    int f = fn_find(s,n); if (f>=0) return f;
    if (nfn >= MAXFN) die("too many functions");
    fns[nfn] = (Fn){.name=s,.nlen=n,.arity=-1,.line=errline,.lib=lib}; tab[nfn] = 0; enter(++nfn); return nfn-1;
}
typedef struct {
    struct { const char *s; int n, ty, r, zero; } v[MAXVAR];
    int n, ni, nf, nest, rty; size_t rets;
} Scope;
static Scope *sc;
static void open_scope(Scope *s, int rty, int nest) { s->n = s->ni = s->nf = 0; s->rets = 0; s->rty = rty; s->nest = nest; sc = s; }
/* Variables live in registers while there are any left: integers in rbx r12-r15, floats
   in xmm8-xmm13. Every Orbit function preserves those, and a variable's stack slot holds
   the caller's copy of its register. Later variables live in their stack slots. */
enum { NREG = 5, NXMM = 6 };
static const uint8_t reg[NREG] = {3,12,13,14,15};
static int find_var(const char *s, int n) {
    for (int i=0;i<sc->n;i++) if (sc->v[i].n==n && same(sc->v[i].s,s,n)) return i;
    return -1;
}
static int new_var(const char *s, int n, int ty) {
    if (sc->n==MAXVAR) die("too many variables");
    int i = sc->n++, r = -1;
    if (i<16) {                                               /* slot within reach of a one-byte offset */
        if (ty==FLOAT) { if (sc->nf<NXMM) r = 8 + sc->nf++; }
        else if (sc->ni<NREG) r = reg[sc->ni++];
    }
    sc->v[i].s = s; sc->v[i].n = n; sc->v[i].ty = ty; sc->v[i].r = r;
    sc->v[i].zero = sc->nest>0;                               /* first set in a branch or loop: starts at 0 */
    return i;
}
static int R(int v) { return sc->v[v].r; }
static int off(int v) { return -8*(v+1); }
static void op3(int rex, int op, int modrm) { eb(rex); eb(op); eb(modrm); }
static void load_to(int r, int v) {                           /* r: 0 = rax, 1 = rcx */
    if (R(v)>=0) op3(0x48|(R(v)>>3)<<2, 0x89, 0xc0|(R(v)&7)<<3|r);
    else { op3(0x48, 0x8b, 0x85|r<<3); e32(off(v)); }
}
static void store(int v) {                                    /* v = rax */
    if (R(v)>=0) op3(0x48|R(v)>>3, 0x89, 0xc0|(R(v)&7));
    else { op3(0x48, 0x89, 0x85); e32(off(v)); }
}
static void fload_to(int x, int v) {                          /* x: 0 = xmm0, 1 = xmm1 */
    if (R(v)>=0) { E("\x66\x41\x0f\x28"); eb(0xc0|x<<3|(R(v)&7)); }
    else { E("\xf2\x0f\x10"); eb(0x85|x<<3); e32(off(v)); }
}
static void fstore(int v) {                                   /* v = xmm0 */
    if (R(v)>=0) { E("\x66\x44\x0f\x28"); eb(0xc0|(R(v)&7)<<3); }
    else { E("\xf2\x0f\x11\x85"); e32(off(v)); }
}
static void keep_reg(int v, int restore) {                    /* save or restore the caller's register */
    if (sc->v[v].ty==FLOAT) { E("\xf2\x44\x0f"); eb(restore ? 0x10 : 0x11); eb(0x45|(R(v)&7)<<3); }
    else op3(0x48|(R(v)>>3)<<2, restore ? 0x8b : 0x89, 0x45|(R(v)&7)<<3);
    eb(off(v));
}

/* ---------- expressions: integers and pointers in rax, floats in xmm0 ---------- */
/* Position of the last constant, variable load and field/element load. They let
   later code rewind and emit something shorter, or turn a load into a store. */
static struct { size_t at, end; int64_t val; } lc;
static struct { size_t at, end; int v; } lv, lf;                 /* integer / float variable */
static struct { size_t at, end; int64_t bits; } fc;             /* float constant */
static struct { size_t at, end; int cc; } cm;                   /* setcc+movzx after a compare */
static struct { size_t at, end; int elem, d, ty; } lm;
static void forget(void) { lc.end = lv.end = lf.end = fc.end = cm.end = lm.end = 0; }
static void rewind_to(size_t at) { len = at; forget(); }
static void label(size_t jump) { patch(jump, len); forget(); }  /* code before a jump target is final */

static void constant(int64_t v) { lc.at = len; movimm(v); lc.end = len; lc.val = v; }
static void fconstant(int64_t b) { fc.at = len; movimm(b); E("\x66\x48\x0f\x6e\xc0"); fc.end = len; fc.bits = b; }
static void to_bits(int ty)   { if (ty==FLOAT) E("\x66\x48\x0f\x7e\xc0"); }   /* movq rax,xmm0 */
static void from_bits(int ty) { if (ty==FLOAT) E("\x66\x48\x0f\x6e\xc0"); }   /* movq xmm0,rax */
static void push(int ty) { to_bits(ty); eb(0x50); }

/* A left operand waiting while the right one is computed. It waits in a scratch register
   if the code in between turns out to make no call, else on the stack: spill() leaves room
   for either, and the end of the wait decides. */
typedef struct { size_t at; int calls, flt, depth; } Spill;
enum { NTMP = 6 };
static const uint8_t tmp[NTMP] = {6,7,8,9,10,11};             /* rsi rdi r8-r11; floats: xmm2-xmm7 */
static int waiting[2], calls;
static Spill spill(int ty) {
    int f = ty==FLOAT; Spill s = {len, calls, f, waiting[f]++};
    if (f) E("\x66\x48\x0f\x7e\xc0\x50"); else E("\x50\x66\x90");
    return s;
}
static void drop(Spill s) { waiting[s.flt]--; rewind_to(s.at); }   /* it never had to leave */
static int in_tmp(Spill s) { return s.calls==calls && s.depth<NTMP; }
static int use_tmp(Spill s) {                                 /* ends the wait; returns the register */
    waiting[s.flt]--;
    if (s.flt) { int t = 2+s.depth; memcpy(code+s.at, (char[]){0x66,0x0f,0x28,(char)(0xc0|t<<3),0x66,(char)0x90}, 6); return t; }
    int t = tmp[s.depth]; memcpy(code+s.at, (char[]){(char)(0x48|t>>3),(char)0x89,(char)(0xc0|(t&7))}, 3); return t;
}
static void unspill(Spill s, int r) {                         /* back to rax (r=0), rcx (r=1) or xmm0 */
    if (!in_tmp(s)) { waiting[s.flt]--; eb(0x58|r); from_bits(s.flt ? FLOAT : INT); return; }
    int t = use_tmp(s);
    if (s.flt) { E("\x66\x0f\x28"); eb(0xc0|t); }
    else op3(0x48|(t>>3)<<2, 0x89, 0xc0|(t&7)<<3|r);
}
static void to_float(int x) {                                 /* xmm0 or xmm1 = rax */
    if (x) E("\x66\x0f\xef\xc9\xf2\x48\x0f\x2a\xc8"); else E("\x66\x0f\xef\xc0\xf2\x48\x0f\x2a\xc0");
}
static void coerce(int from, int to) {
    if (from==STR || to==STR) {
        if (from==to) return;
        if (to==STR) die("this needs a string; convert with str(x)");
        die("this is a string, not a number");
    }
    if (to==FLOAT && from!=FLOAT) {
        if (from>=STRUCT) die("a struct is not a number");
        to_float(0);
    } else if (to!=FLOAT && from==FLOAT) die("this needs an integer, not a float; convert with int(x)");
    else if (from>=STRUCT && to>=STRUCT && from!=to) die("this is a different struct type");
}
static int expr(void);
static void compared(int prec, int cc);
static void int_expr(void) { coerce(expr(), INT); }

static void to_rcx(Spill s, size_t mid);
static int find_struct(const char *s, int n) {
    for (int i=0;i<nstruct;i++) if (structs[i].nlen==n && same(structs[i].name,s,n)) return i;
    return -1;
}
static int type_name(void) {
    int ty = INT;
    if (tk.t==K_FLOAT) ty = FLOAT;
    else if (tk.t==K_STR) ty = STR;
    else if (tk.t==T_ID) { int k = find_struct(tk.s,tk.n); if (k<0) die("unknown type '%.*s'", tk.n, tk.s); ty = STRUCT+k; }
    else if (tk.t!=K_INT) die("expected a type");
    next(); return ty;
}
/* Evaluate "(a, b, ...)" and push the values; with keep, the last one stays in rax or xmm0.
   pty gives the wanted types, or NULL for all integers. */
static int args(const int16_t *pty, int keep) {
    int n = 0; want("(");
    if (eat(")")) return 0;
    for (;;) {
        if (n==MAXARG) die("too many arguments");
        int to = pty ? pty[n] : INT, ty = expr(); n++;
        if (!pty && ty==STR) ty = INT;                        /* sys, peek, ...: the address of its bytes */
        coerce(ty,to);
        int more = isop(",");
        if (more || !keep) push(to);
        if (!more) break;
        next();
    }
    want(")");
    return n;
}
static void arity(int n, int need, const char *what) { if (n!=need) die("%s takes %d argument(s)", what, need); }

/* ---------- strings, global variables, built-in functions ---------- */
/* Library functions are written in Orbit (see `library` below) and compiled into a
   program only when it uses them. The last argument is in rax, the others are pushed. */
static void libcall(const char *name, int nargs) {
    int was = lib; lib = 1; int f = fn_slot(name,strlen(name)); lib = was; calls++;
    E("\xff\x14\x25"); e32(TAB_BASE + 8*f); if (nargs>1) { E("\x48\x81\xc4"); e32(8*(nargs-1)); }
}
static int64_t lit_end(char *at, char *d) {                   /* the bytes of a string constant are written: finish it */
    int64_t n = d-at, zero = 0; memcpy(at-8,&n,8); memcpy(d,&zero,8); nlit = (nlit+8+n+1+7) & ~7UL; return (int64_t)at;
}
static int64_t literal(void) {                                /* store the string token; returns its address */
    if (nlit+tk.n+32 >= LIT_CAP) die("program too large");
    char *at = (char*)LIT_BASE+nlit+8, *d = at;
    for (const char *p=tk.s,*end=p+tk.n;p<end;) *d++ = character(&p,end);
    next(); return lit_end(at,d);
}
/* left is waiting on the stack, right is in rax: "+" joins two strings, comparisons compare their bytes */
static int str_op(const char *op, int prec, int cc, int l, int r) {
    if (l!=STR || r!=STR) die("'%s' needs a string on both sides; convert with str(x)", op);
    if (prec!=6 && prec!=7 && *op!='+') die("'%s' needs numbers, not strings", op);
    waiting[0]--; libcall(*op=='+' ? "cat" : "cmp", 2);
    if (*op=='+') return STR;
    E("\x48\x85\xc0\x0f"); eb(cc); E("\xc0\x0f\xb6\xc0"); compared(prec,cc);   /* test rax,rax; setcc al; movzx eax,al */
    return INT;
}
static int to_str(void) {                                     /* str(x), or str(address, bytes) */
    next(); want("("); int ty = expr();
    calls++;
    if (eat(",")) { if (ty==FLOAT) die("an address needs an integer"); eb(0x50); int_expr(); E("\x48\x89\xc2\x5e"); patch(jmp32("\xe8",1), rt_keep); }
    else if (ty!=STR) patch(jmp32("\xe8",1), ty==FLOAT ? rt_fstr : rt_istr);
    want(")"); return STR;
}
/* A global variable is a slot in the call table that holds a value instead of a code
   address. Its type is fixed by "$x: type" or by its first assignment; until then it is 0. */
static int global(int ty, int at) {                           /* the token is $name, in line `at`; ty<0: an integer unless known */
    int f = fn_slot(tk.s,tk.n); Fn *F = &fns[f];
    if (!F->defined) { F->defined = GLOBAL; F->rty = ty<0 ? INT : ty; F->line = at; }
    return f;
}
static int global_value(void) {
    int f = global(-1,errline); next();
    E("\x48\x8b\x04\x25"); e32(TAB_BASE + 8*f); from_bits(fns[f].rty); return fns[f].rty;
}
static const char *type_text(int ty) { return ty==INT ? "integers" : ty==FLOAT ? "floats" : ty==STR ? "strings" : "structs"; }
static int global_set(void) {                                 /* $x: type, $x = value, $x: type = value; 0 if it is neither */
    const char *name = tk.s, *p = src; int nl = tk.n, at = errline;
    while (*p==' ' || *p=='\t') p++;
    if (*p!=':' && (*p!='=' || p[1]=='=')) return 0;
    if (*p==':') {
        Token t = tk; next(); next(); int ty = type_name(); Token after = tk;
        tk = t; int f = global(ty,at); tk = after;
        if (fns[f].rty!=ty) die("'%.*s' holds %s since line %d; declare it before it is used", nl, name, type_text(fns[f].rty), fns[f].line);
        if (first) fns[f].fixed = 1;
        if (!eat("=")) return 1;
    } else { next(); next(); }
    int ty = expr(), f = fn_find(name,nl);
    if (f<0) { Token t = tk; tk.s = name; tk.n = nl; f = global(ty,at); tk = t; }
    int to = fns[f].rty;
    if (ty!=to && (ty==STR || to==STR || (ty==FLOAT && to==INT))) {
        if (to==INT) die("'%.*s' holds integers since line %d; declare it first: %.*s: %s", nl, name, fns[f].line, nl, name, ty==STR ? "str" : "float");
        die("'%.*s' holds %s since line %d, not %s", nl, name, type_text(to), fns[f].line, type_text(ty));
    }
    coerce(ty,to); to_bits(to); E("\x48\x89\x04\x25"); e32(TAB_BASE + 8*f); return 1;
}
static int builtin(int f);
static int rewrite(void);
static void hook(void *fn);
static void refused(void);

static int atom(void) {
    int t = tk.t;
    if (t==T_NUM) { constant(tk.num); next(); return INT; }
    if (t==T_FLT) { int64_t b; memcpy(&b,&tk.flt,8); fconstant(b); next(); return FLOAT; }
    if (eat("(")) { int ty = expr(); want(")"); return ty; }
    if (t==K_FLOAT) { next(); want("("); int ty = expr(); want(")"); coerce(ty,FLOAT); return FLOAT; }
    if (t==K_INT)   { next(); want("("); int ty = expr(); want(")"); if (ty==FLOAT) E("\xf2\x48\x0f\x2c\xc0"); if (ty==STR) libcall("num",1); return INT; }
    if (t==T_STR) { constant(literal()); return STR; }
    if (t==K_STR) return to_str();
    if (t==T_GLO) return global_value();
    if (t==K_REWRITE) return rewrite();
    if (t==K_PEEK8) { next(); arity(args(0,1),1,"peek8"); E("\x48\x0f\xb6\x00"); return INT; }
    if (t==K_PEEK)  { next(); arity(args(0,1),1,"peek");  E("\x48\x8b\x00"); return INT; }
    if (t==K_POKE8) { next(); arity(args(0,1),2,"poke8"); E("\x59\x88\x01"); return INT; }
    if (t==K_POKE)  { next(); arity(args(0,1),2,"poke");  E("\x59\x48\x89\x01"); return INT; }
    if (t==K_ALLOC) { next(); arity(args(0,1),1,"alloc"); calls++; patch(jmp32("\xe8",1), rt_alloc); return INT; }
    if (t==K_SYS) { /* sys(nr, up to 6 args): any Linux system call */
        next(); int n = args(0,0); calls++; if (n<1||n>7) die("sys takes 1 to 7 arguments");
        /* pop into rax rdi rsi rdx r10 r8 r9 */
        static const char *pop[] = {"\x58","\x5f","\x5e","\x5a","\x41\x5a","\x41\x58","\x41\x59"};
        static const char *zero[] = {"","\x31\xff","\x31\xf6","\x31\xd2","\x45\x31\xd2","\x45\x31\xc0","\x45\x31\xc9"};
        for (int i=6;i>=n;i--) emit(zero[i], strlen(zero[i]));   /* arguments left out are 0 */
        for (int i=n-1;i>=0;i--) emit(pop[i], strlen(pop[i]));
        E("\x0f\x05"); return INT;
    }
    if (t==T_ID) {
        const char *s = tk.s; int n = tk.n, at = errline; next();
        if (!isop("(")) {
            int v = find_var(s,n);
            if (v<0) {
                int c = const_find(s,n); if (c<0) { errline = at; die("unknown variable '%.*s'", n, s); }
                if (consts[c].ty==FLOAT) fconstant(consts[c].v); else constant(consts[c].v);
                return consts[c].ty;
            }
            size_t from = len;
            if (sc->v[v].ty==FLOAT) { fload_to(0,v); lf.at = from; lf.end = len; lf.v = v; }
            else { load_to(0,v); lv.at = from; lv.end = len; lv.v = v; }
            return sc->v[v].ty;
        }
        int k = find_struct(s,n);
        if (k>=0) {                                           /* Name() or Name(every field) */
            int16_t want_ty[MAXARG]; Struct *S = &structs[k];
            for (int i=0;i<MAXARG;i++) want_ty[i] = i<S->n ? S->f[i].ty : INT;
            int c = args(want_ty,0); calls++;
            if (c && c!=S->n) die("'%.*s' takes 0 or %d values", n, s, S->n);
            movimm(8*(S->n?S->n:1)); patch(jmp32("\xe8",1), rt_alloc);
            for (int i=c-1;i>=0;i--) { E("\x59\x48\x89\x88"); e32(8*i); }   /* pop rcx; mov [rax+8i],rcx */
            return STRUCT+k;
        }
        int f = fn_slot(s,n); if (fns[f].builtin) return builtin(f);
        int c = args(fns[f].pty,1); calls++;
        if (fns[f].arity<0) fns[f].arity = c;
        else if (fns[f].arity!=c) die("'%.*s' takes %d argument(s)", n, s, fns[f].arity);
        E("\xff\x14\x25"); e32(TAB_BASE + 8*f);               /* call [slot] */
        if (c>1) { E("\x48\x81\xc4"); e32(8*(c-1)); }         /* the last one was not pushed */
        return fns[f].rty;
    }
    die("expected a value");
}
static int primary(void) {
    room();
    if (eat("-")) {
        size_t at = len; int ty = primary(); if (ty==STR) coerce(ty,INT);
        if (ty>=STRUCT) die("a struct is not a number");
        if (ty==FLOAT && fc.at==at && fc.end==len) { int64_t b = fc.bits; rewind_to(at); fconstant(b ^ INT64_MIN); }
        else if (ty==FLOAT) E("\x48\xb8\0\0\0\0\0\0\0\x80\x66\x48\x0f\x6e\xc8\x66\x0f\x57\xc1");
        else if (lc.at==at && lc.end==len) { int64_t v = lc.val; rewind_to(at); constant((int64_t)-(uint64_t)v); }
        else E("\x48\xf7\xd8");
        return ty;
    }
    if (eat("!")) { coerce(primary(),INT); E("\x48\x85\xc0\x0f\x94\xc0\x0f\xb6\xc0"); return INT; }
    int ty = atom();
    for (;;) {
        if (eat(".")) {
            if (ty<STRUCT) die("'.' needs a struct value");
            Struct *S = &structs[ty-STRUCT]; int i;
            for (i=0;i<S->n;i++) if (S->f[i].n==tk.n && same(S->f[i].s,tk.s,tk.n)) break;
            if (i==S->n) die("'%.*s' has no field '%.*s'", S->nlen, S->name, tk.n, tk.s);
            ty = S->f[i].ty; next();
            lm.at = len; if (ty==FLOAT) E("\xf2\x0f\x10\x80"); else E("\x48\x8b\x80"); e32(8*i);
            lm.end = len; lm.elem = 0; lm.d = 8*i; lm.ty = ty;
        } else if (isop("[") && errline==prevline) {          /* a[i]: 8-byte integer element */
            int bytes = ty==STR; if (!bytes) coerce(ty,INT);
            next();
            Spill s = spill(INT); size_t mid = len; int_expr(); want("]"); to_rcx(s,mid);
            if (bytes) { E("\x0f\xb6\x04\x08"); ty = INT; continue; }   /* movzx eax,byte [rax+rcx] */
            lm.at = len; E("\x48\x8b\x04\xc8"); lm.end = len; lm.elem = 1; lm.ty = ty = INT;
        } else return ty;
    }
}
static const struct { const char *op; int prec; const char *code; int n; const char *fcode; int fn; uint8_t rr, imm; } bin[] = {
/* rr / imm: one-byte opcodes for "op rax,reg" and "op rax,imm32", 0 if there is none */
#define B(o,p,c,f) {o,p,c,sizeof(c)-1,f,sizeof(f)-1,0,0}
#define S(o,p,c,f,rr,im) {o,p,c,sizeof(c)-1,f,sizeof(f)-1,rr,im}
/* 32-bit divide when both operands are small and positive: several times faster */
#define DIV "\x48\x89\xc2\x48\x09\xca\x48\xc1\xea\x20\x75\x04\xf7\xf1\xeb\x05\x48\x99\x48\xf7\xf9"
#define CMP(cc) "\x48\x39\xc8\x0f" cc "\xc0\x0f\xb6\xc0"
/* xmm0 < xmm1 is tested as xmm1 > xmm0 so that NaN compares false */
#define FGT(cc) "\x66\x0f\x2e\xc1\x0f" cc "\xc0\x0f\xb6\xc0"
#define FLT(cc) "\x66\x0f\x2e\xc8\x0f" cc "\xc0\x0f\xb6\xc0"
    B("||",1,"",""), B("&&",2,"",""),
    S("|",3,"\x48\x09\xc8","",0x09,0x0d), S("^",4,"\x48\x31\xc8","",0x31,0x35), S("&",5,"\x48\x21\xc8","",0x21,0x25),
    S("==",6,CMP("\x94"),"\x66\x0f\x2e\xc1\x0f\x9b\xc1\x0f\x94\xc0\x20\xc8\x0f\xb6\xc0",0x39,0x3d),
    S("!=",6,CMP("\x95"),"\x66\x0f\x2e\xc1\x0f\x9a\xc1\x0f\x95\xc0\x08\xc8\x0f\xb6\xc0",0x39,0x3d),
    S("<",7,CMP("\x9c"),FLT("\x97"),0x39,0x3d), S("<=",7,CMP("\x9e"),FLT("\x93"),0x39,0x3d),
    S(">",7,CMP("\x9f"),FGT("\x97"),0x39,0x3d), S(">=",7,CMP("\x9d"),FGT("\x93"),0x39,0x3d),
    B("<<",8,"\x48\xd3\xe0",""), B(">>",8,"\x48\xd3\xf8",""),
    S("+",9,"\x48\x01\xc8","\xf2\x0f\x58\xc1",0x01,0x05), S("-",9,"\x48\x29\xc8","\xf2\x0f\x5c\xc1",0x29,0x2d),
    B("*",10,"\x48\x0f\xaf\xc1","\xf2\x0f\x59\xc1"), B("/",10,DIV,"\xf2\x0f\x5e\xc1"),
    B("%",10,DIV "\x48\x89\xd0",""),
};
static void rcx_const(int64_t b) { if (b>=0 && b<=0x7fffffff) { eb(0xb9); e32(b); } else { E("\x48\xb9"); e64(b); } }
/* The value compiled since `mid` belongs in rcx and the waiting one in rax. A constant or
   variable is simply loaded into rcx instead, so the other one never has to wait. */
static void to_rcx(Spill s, size_t mid) {
    int64_t b = lc.val; int v = lv.v;
    if (lc.at==mid && lc.end==len) { drop(s); rcx_const(b); }
    else if (lv.at==mid && lv.end==len) { drop(s); load_to(1,v); }
    else { E("\x48\x89\xc1"); unspill(s,0); }
}
/* jump taken when the condition just compiled is false; returns the patch site */
static size_t jump_false(void) {
    if (cm.end==len) { int cc = cm.cc; rewind_to(cm.at); eb(0x0f); eb((cc^1)-0x10); size_t at = len; e32(0); return at; }
    E("\x48\x85\xc0"); return jmp32("\x0f\x84",2);
}
static void truth(void) { if (cm.end!=len) E("\x48\x85\xc0\x0f\x95\xc0\x0f\xb6\xc0"); }   /* rax = rax != 0 */
static void compared(int prec, int cc) { if (prec==6 || prec==7) { cm.end = len; cm.at = len-6; cm.cc = cc; } }
/* rax = rax op b for a constant b, where that beats the general code */
static int by_constant(const char *o, int64_t b) {
    int k = 0; while (k<62 && (1LL<<k)<b) k++;                /* k = ceil(log2 b) */
    if (o[0]=='*' && b==(int32_t)b) { E("\x48\x69\xc0"); e32(b); return 1; }          /* imul rax,rax,b */
    if (o[0]=='<' && o[1]=='<') { E("\x48\xc1\xe0"); eb(b&63); return 1; }            /* shl rax,b */
    if (o[0]=='>' && o[1]=='>') { E("\x48\xc1\xf8"); eb(b&63); return 1; }            /* sar rax,b */
    if ((o[0]!='/' && o[0]!='%') || b<1 || b>=(1LL<<62)) return 0;
    int rem = o[0]=='%';
    if (b==1) { if (rem) E("\x31\xc0"); return 1; }
    if ((1LL<<k)==b && k<32) {                                /* power of two, rounding toward zero */
        E("\x48\x8d\x88"); e32(b-1);                          /* lea rcx,[rax+b-1] */
        E("\x48\x85\xc0\x48\x0f\x49\xc8\x48\xc1\xf9"); eb(k); /* test rax,rax; cmovns rcx,rax; sar rcx,k */
        if (rem) { E("\x48\xc1\xe1"); eb(k); E("\x48\x29\xc8"); }                     /* shl rcx,k; sub rax,rcx */
        else E("\x48\x89\xc8");
        return 1;
    }
    /* Granlund & Montgomery, "Division by Invariant Integers using Multiplication", fig. 5.1 */
    uint64_t m = (uint64_t)(((unsigned __int128)1<<(63+k))/(uint64_t)b + 1);
    E("\x48\x89\xc1\x48\xba"); e64(m);                        /* mov rcx,rax; mov rdx,m */
    E("\x48\xf7\xea\x48\x01\xca\x48\xc1\xfa"); eb(k-1);       /* imul rdx; add rdx,rcx; sar rdx,k-1 */
    E("\x48\x89\xc8\x48\xc1\xf8\x3f\x48\x29\xc2");            /* rdx -= rcx>>63: rdx = quotient */
    if (!rem) { E("\x48\x89\xd0"); return 1; }
    if (b==(int32_t)b) { E("\x48\x69\xd2"); e32(b); }         /* imul rdx,rdx,b */
    else { E("\x48\xb8"); e64(b); E("\x48\x0f\xaf\xd0"); }    /* mov rax,b; imul rdx,rax */
    E("\x48\x29\xd1\x48\x89\xc8");                            /* rax = rcx - rdx */
    return 1;
}
static int fold(const char *o, int64_t a, int64_t b, int64_t *r) {
    uint64_t x = a, y = b;
    switch (o[0]) {
    case '+': *r = x+y; return 1;
    case '-': *r = x-y; return 1;
    case '*': *r = x*y; return 1;
    case '&': *r = x&y; return 1;
    case '|': *r = x|y; return 1;
    case '^': *r = x^y; return 1;
    case '=': *r = a==b; return 1;
    case '!': *r = a!=b; return 1;
    case '<': *r = o[1]=='<' ? (int64_t)(x<<(y&63)) : o[1] ? a<=b : a<b; return 1;
    case '>': *r = o[1]=='>' ? a>>(y&63) : o[1] ? a>=b : a>b; return 1;
    }
    return 0;                                                 /* / and % keep their run-time behaviour */
}
static int climb(int min) {
    size_t begin = len;
    int ty = primary();
    for (;;) {
        int i, N = sizeof bin/sizeof *bin;
        for (i=0;i<N;i++) if (isop(bin[i].op)) break;
        if (i==N || bin[i].prec<min) return ty;
        next();
        if (bin[i].prec<=2) {                                 /* short circuit */
            coerce(ty,INT); truth(); E("\x48\x85\xc0");
            size_t j = jmp32(bin[i].prec==1 ? "\x0f\x85" : "\x0f\x84", 2);
            coerce(climb(bin[i].prec+1),INT);
            truth(); label(j); ty = INT; continue;
        }
        int lconst = ty==INT && lc.at==begin && lc.end==len; int64_t a = lc.val;
        Spill s = spill(ty); size_t mid = len; int rt = climb(bin[i].prec+1);
        if (ty==STR || rt==STR) { ty = str_op(bin[i].op, bin[i].prec, (uint8_t)bin[i].code[4], ty, rt); continue; }
        if (ty==FLOAT || rt==FLOAT) {
            if (!bin[i].fn) die("'%s' needs integers", bin[i].op);
            if (ty>=STRUCT || rt>=STRUCT) die("a struct is not a number");
            int var_r = lf.at==mid && lf.end==len, const_r = fc.at==mid && fc.end==len, v = lf.v; int64_t bits = fc.bits;
            if (var_r || const_r) {
                drop(s); if (ty!=FLOAT) to_float(0);
                if (const_r) { movimm(bits); E("\x66\x48\x0f\x6e\xc8"); }
                else if (R(v)>=0 && bin[i].prec>=9) {         /* op xmm0,xmmN */
                    E("\xf2\x41\x0f"); eb(bin[i].fcode[2]); eb(0xc0|(R(v)&7)); ty = FLOAT; continue;
                } else fload_to(1,v);
            } else {
                if (rt==FLOAT) E("\x66\x0f\x28\xc8"); else to_float(1);
                unspill(s,0); if (ty!=FLOAT) to_float(0);
            }
            emit(bin[i].fcode, bin[i].fn);
            if (bin[i].prec==7) compared(7, (uint8_t)bin[i].fcode[5]);
            ty = bin[i].prec>=9 ? FLOAT : INT;
            continue;
        }
        int64_t r, b = lc.val; int v = lv.v, p = bin[i].prec, cc = p==6||p==7 ? (uint8_t)bin[i].code[4] : 0;
        int rconst = lc.at==mid && lc.end==len, rvar = lv.at==mid && lv.end==len;
        int plain = !rconst && !rvar, test = p==6 || p==7;
        if (lconst && rconst && fold(bin[i].op,a,b,&r)) { drop(s); rewind_to(begin); constant(r); }
        else if (rconst && !bin[i].imm) { drop(s); if (!by_constant(bin[i].op,b)) { rcx_const(b); emit(bin[i].code, bin[i].n); } }
        else if ((rconst && b==(int32_t)b) || (bin[i].rr && rvar && R(v)>=0) || (bin[i].rr && plain && in_tmp(s) && *bin[i].op!='-')) {
            if (rconst) { drop(s); eb(0x48); eb(bin[i].imm); e32(b); }                                  /* op rax,imm32 */
            else if (rvar) { drop(s); op3(0x48|(R(v)>>3)<<2, bin[i].rr, 0xc0|(R(v)&7)<<3); }            /* op rax,reg */
            else { int t = use_tmp(s); if (test) op3(0x48|t>>3, 0x39, 0xc0|(t&7)); else op3(0x48|(t>>3)<<2, bin[i].rr, 0xc0|(t&7)<<3); }
            if (test) emit(bin[i].code+3, 6);
            compared(p,cc);
        } else { to_rcx(s,mid); emit(bin[i].code, bin[i].n); compared(p,cc); }
        ty = INT;
    }
}
static int expr(void) { return climb(1); }

/* ---------- statements ---------- */
static void statement(void);
static void guarded(int top);
static const char *blockend;                                  /* just behind the last '}' */
static void block(void) {
    want("{"); sc->nest++;
    while (!isop("}")) {
        if (tk.t==T_EOF) { if (!force) die("missing '}'"); warn("repaired: added '}' at the end of the file"); break; }
        guarded(0);
    }
    blockend = src; sc->nest--; eat("}");
}

static void charout(char c) {
    size_t over = jmp32("\xe9",1), at = len; eb(c); patch(over,len);
    E("\x48\xbe"); e64(CODE_BASE+at); E("\xba\x01\0\0\0");
    patch(jmp32("\xe8",1), rt_str);
}
static void statement(void) {
    int t = tk.t; room();
    if (t==K_PRINT) {
        next();
        for (int first=1;;first=0) {
            if (!first) charout(' ');
            int ty = expr(); patch(jmp32("\xe8",1), ty==FLOAT ? rt_flt : ty==STR ? rt_pstr : rt_int);
            if (!eat(",")) break;
        }
        charout('\n');
    } else if (t==K_IF) {
        next(); int_expr();
        size_t no = jump_false(); block();
        if (tk.t==K_ELSE) {
            next(); size_t end = jmp32("\xe9",1); label(no);
            if (tk.t==K_IF) statement(); else block();
            label(end);
        } else label(no);
    } else if (t==K_WHILE) {
        next(); forget(); size_t top = len; int_expr();
        size_t out = jump_false(); block();
        patch(jmp32("\xe9",1), top); label(out);
    } else if (t==K_RET) {
        if (sc->rty<0) die("ret outside a function");
        next();
        coerce(expr(), sc->rty);
        size_t j = jmp32("\xe9",1); uint32_t prev = sc->rets; memcpy(code+j,&prev,4); sc->rets = j;   /* chained, patched in finish() */
    } else if (t==K_REWRITE) {                                /* nobody looks at the answer: complain if it is refused */
        rewrite(); E("\x48\x85\xc0"); size_t ok = jmp32("\x0f\x84",2); hook(refused); label(ok);
    } else if (t==T_GLO && global_set()) {
    } else {
        if (t==T_ID) {                                        /* name = value */
            const char *save = src, *s = tk.s; Token first = tk; int n = tk.n, sl = line, el = errline, pl = prevline;
            next();
            if (eat("=")) {
                int ty = expr(), v = find_var(s,n);
                if (v<0) v = new_var(s,n,ty);                 /* first assignment fixes the type */
                else { coerce(ty, sc->v[v].ty); ty = sc->v[v].ty; }
                if (ty==FLOAT) fstore(v); else store(v);
                return;
            }
            src = save; line = sl; tk = first; errline = el; prevline = pl;
        }
        expr();
        if (isop("=")) {                                      /* p.field = value, a[i] = value */
            if (!lm.end || lm.end!=len) die("cannot assign to this");
            int elem = lm.elem, d = lm.d, to = lm.ty; next();
            rewind_to(lm.at); if (elem) E("\x48\x8d\x04\xc8");   /* lea rax,[rax+rcx*8] */
            Spill s = spill(INT); size_t mid = len; int ty = expr();
            int64_t b = lc.val; int v = lv.v, k = lc.at==mid && lc.end==len, r = lv.at==mid && lv.end==len;
            coerce(ty,to);
            if (to!=FLOAT && (k || r)) { drop(s); E("\x48\x89\xc1"); if (k) movimm(b); else load_to(0,v); }
            else unspill(s,1);
            if (to==FLOAT) E("\xf2\x0f\x11\x81"); else E("\x48\x89\x81");   /* mov [rcx+d],value */
            e32(elem ? 0 : d);
        }
    }
}

/* ---------- functions and units ---------- */
static void nops(int n) {
    static const char *const nop[] = {"", "\x90", "\x66\x90", "\x0f\x1f\x00", "\x0f\x1f\x40\x00", "\x0f\x1f\x44\x00\x00", "\x66\x0f\x1f\x44\x00\x00",
        "\x0f\x1f\x80\x00\x00\x00\x00", "\x0f\x1f\x84\x00\x00\x00\x00\x00", "\x66\x0f\x1f\x84\x00\x00\x00\x00\x00"};
    for (int k;n>0;n-=k) { k = n>9 ? 9 : n; emit(nop[k],k); }
}
/* The prologue leaves room to save the integer registers, then for a jump to anything
   less common. finish() fills it in once the variables are known. */
enum { SAVES = 4*NREG };
static size_t prologue(void) {
    forget(); E("\x55\x48\x89\xe5\x48\x81\xec"); size_t at = len; e32(0); nops(SAVES+5);
    return at;
}
static void finish(size_t at) {
    uint32_t n = (sc->n*8 + 15) & ~15; memcpy(code+at,&n,4);
    for (size_t j=sc->rets;j;) { uint32_t prev; memcpy(&prev,code+j,4); patch(j,len); j = prev; }
    for (int v=0;v<sc->n;v++) if (R(v)>=0) keep_reg(v,1);
    E("\xc9\xc3");
    size_t cold = len, hook = at+4+SAVES;                     /* float registers and variables that start at 0 */
    for (int v=0;v<sc->n;v++) if (R(v)>=0 && sc->v[v].ty==FLOAT) keep_reg(v,0);
    for (int v=0;v<sc->n;v++) if (sc->v[v].zero) {
        int r = R(v), rr = 0xc0|(r&7)<<3|(r&7);
        if (r<0) { E("\x48\xc7\x85"); e32(off(v)); e32(0); }  /* mov qword [rbp+off],0 */
        else if (sc->v[v].ty==FLOAT) { E("\x45\x0f\x57"); eb(rr); }                  /* xorps */
        else op3(r>7 ? 0x4d : 0x48, 0x31, rr);                /* xor */
    }
    int extra = len>cold;
    if (extra) patch(jmp32("\xe9",1), hook+5);
    size_t end = len; len = at+4;
    for (int v=0;v<sc->n;v++) if (R(v)>=0 && sc->v[v].ty!=FLOAT) keep_reg(v,0);
    nops(hook-len + (extra ? 0 : 5));
    if (extra) patch(jmp32("\xe9",1), cold);
    len = end;
}

static void warn_code(const char *what, int ln) {              /* print to stderr when reached */
    char m[96]; int n = snprintf(m, sizeof m, "orbit: %s (line %d)\n", what, ln);
    size_t over = jmp32("\xe9",1), at = len; emit(m,n); patch(over,len);
    E("\x48\xbe"); e64(CODE_BASE+at); eb(0xba); e32(n); E("\xbf\x02\0\0\0\xb8\x01\0\0\0\x0f\x05");
}

/* ---------- units ---------- */
/* A unit is one piece of source: a file, or the text given to `rewrite`. It compiles
   completely or changes nothing: what it adds is cut off again at the marks taken when it
   began, and every function it replaces is noted here first. The notes stay when it is in
   place, so undo() can go back through them, unit by unit. */
typedef struct { size_t len, nlit, ntext; int nfn, nstruct, nconst; } Marks;
typedef struct { int f; uint64_t at; union { Fn old; Marks marks; }; } Undo;   /* f<0: a unit began here */
static Undo *const undo = (Undo*)UNDO_BASE; static int nundo, unit_at, undo_floor; static size_t unit_text;
static Marks base;
static int depth, floor_depth;                               /* how many units are noted, and how many of them undo() must leave */
_Static_assert(MAXFN*sizeof(Undo) <= TEXT_BASE-UNDO_BASE, "tables overlap");
/* No room for more notes: the older half of the units can no longer be taken back. The one that begins at `latest` stays. */
static void drop_notes(int latest) {
    int i = nundo/2, n = 0; while (i<latest && undo[i].f>=0) i++;
    if (i>latest) i = latest;
    for (int j=0;j<i;j++) n += undo[j].f<0;
    for (int j=i;j<nundo;j++) undo[j-i] = undo[j];
    nundo -= i; unit_at = latest-i; depth -= n; undo_floor = undo_floor>i ? undo_floor-i : 0; floor_depth = floor_depth>n ? floor_depth-n : 0;
}
static void begin_unit(void) {
    if (nundo==MAXFN) drop_notes(nundo);
    depth++;
    base = (Marks){len,nlit,unit_text,nfn,nstruct,nconst}; unit_at = nundo; undo[nundo].f = -1; undo[nundo++].marks = base;
}
static void note(int f) {
    if (nundo==MAXFN) {
        if (!unit_at) die("too many functions");
        drop_notes(unit_at);
    }
    undo[nundo].f = f; undo[nundo].at = tab[f]; undo[nundo++].old = fns[f];
}
static void drop_names(int n) { while (nfn > n) leave(nfn--); }
static void rollback(void) {                                  /* to where the latest unit began */
    while (undo[--nundo].f>=0) { Undo *u = &undo[nundo]; fns[u->f] = u->old; tab[u->f] = u->at; }
    base = undo[nundo].marks; depth--; drop_names(base.nfn);
    while (nconst > base.nconst) leave(-nconst--);
    rewind_to(base.len); nlit = base.nlit; nstruct = base.nstruct;
}

static int same_text(int64_t a, int64_t b) {                 /* two string constants */
    int64_t n = *(int64_t*)(a-8); return n==*(int64_t*)(b-8) && same((char*)a,(char*)b,n);
}
static void structure(void) {                                 /* struct Name { a, b: type } */
    const char *text = tk.s; next(); if (tk.t!=T_ID) die("expected a struct name");
    const char *name = tk.s; int nl = tk.n, k = find_struct(name,nl), known = k>=0 && structs[k].done; next();
    if (k<0) {                                                /* visible to its own fields */
        if (nstruct==MAXSTRUCT) die("too many structs");
        k = nstruct++; structs[k] = (Struct){.name=name,.nlen=nl};
    }
    Struct S = {.name=name,.text=text,.nlen=nl,.done=1}; want("{");
    while (!isop("}")) {
        if (tk.t!=T_ID) die("bad field in struct");
        if (S.n==MAXARG) die("too many fields");
        S.f[S.n].s = tk.s; S.f[S.n].n = tk.n; next();
        S.f[S.n++].ty = eat(":") ? type_name() : INT;
        eat(",");
    }
    S.tlen = src-text; next();
    if (!known) { structs[k] = S; return; }
    int eq = S.n==structs[k].n;                               /* saying the same again is fine */
    for (int i=0;eq && i<S.n;i++) eq = S.f[i].ty==structs[k].f[i].ty && S.f[i].n==structs[k].f[i].n && same(S.f[i].s,structs[k].f[i].s,S.f[i].n);
    if (!eq) die("struct '%.*s' already exists with other fields", nl, name);
}
/* const NAME = value, NAME = value ...: a name for a number or a string that is known now */
static void constants(void) {
    do {
        next(); if (tk.t!=T_ID) die("expected a name for the constant");
        const char *name = tk.s; int nl = tk.n, at = errline; next(); want("=");
        size_t begin = len, strings = nlit; forget(); int ty = expr(), here = errline; int64_t v = lc.val;
        errline = at;                                         /* the next token may be on another line */
        if (fc.at==begin && fc.end==len) v = fc.bits; else if (lc.at!=begin || lc.end!=len) die("'%.*s' needs a value that is known when it is compiled", nl, name);
        rewind_to(begin); const char *end = tk.s; while (end>name && (end[-1]==' ' || end[-1]=='\t' || end[-1]=='\r' || end[-1]=='\n')) end--;
        int c = const_find(name,nl);
        if (c<0) {
            if (nconst==MAXCONST) die("too many constants");
            c = nconst++; consts[c] = (Const){name,name,nl,end-name,ty,at,v}; enter(-1-c);
        } else if (consts[c].ty!=ty || (ty==STR ? !same_text(consts[c].v,v) : consts[c].v!=v)) die("'%.*s' has another value since line %d", nl, name, consts[c].line);
        else nlit = strings;                                  /* saying the same again is fine */
        errline = here;
    } while (isop(","));
}
typedef struct { const char *s[MAXARG]; int n[MAXARG], count, rty; int16_t ty[MAXARG]; } Params;
static void signature(Params *p) {                            /* (a, b: type) -> type */
    p->count = 0; p->rty = INT; for (int i=0;i<MAXARG;i++) p->ty[i] = INT;
    want("(");
    if (!eat(")")) {
        do {
            if (tk.t!=T_ID) die("bad parameter");
            if (p->count==MAXARG) die("too many parameters");
            for (int i=0;i<p->count;i++) if (p->n[i]==tk.n && same(p->s[i],tk.s,tk.n)) die("parameter '%.*s' is repeated", tk.n, tk.s);
            p->s[p->count] = tk.s; p->n[p->count] = tk.n; next();
            if (eat(":")) p->ty[p->count] = type_name();
            p->count++;
        } while (eat(","));
        want(")");
    }
    if (eat("->")) p->rty = type_name();
}
static int same_types(const Fn *F, const Params *p) {
    if (F->rty!=p->rty) return 0;
    for (int i=0;i<MAXARG;i++) if (F->pty[i]!=p->ty[i]) return 0;
    return 1;
}
static void function(void) {
    const char *text = tk.s; int fixed = tk.t==K_FIXED;
    if (fixed) { next(); if (tk.t!=K_FN) die("expected fn after fixed"); }
    next(); if (tk.t!=T_ID) die("expected function name");
    const char *name = tk.s; int nl = tk.n, at = errline; next();
    Params p; signature(&p);
    int f = fn_slot(name,nl); Fn *F = &fns[f];
    if (F->builtin) die("'%.*s' is built in", nl, name);
    if (F->defined && tab[f] >= CODE_BASE+base.len) die("'%.*s' is already defined in line %d", nl, name, F->line);   /* in this unit; only a later one may replace it */
    if (F->defined && F->fixed) die("'%.*s' is fixed and cannot be replaced", nl, name);
    if (F->arity>=0 && F->arity!=p.count) die("'%.*s' has a different argument count elsewhere", nl, name);
    if (F->arity>=0 && !same_types(F,&p))
        die(F->defined ? "'%.*s' was defined with other types" : "'%.*s' uses types, so define it before calling it", nl, name);
    if (f<base.nfn) note(f);                                  /* older than this unit: be ready to put it back */
    F->arity = p.count; F->rty = p.rty; memcpy(F->pty,p.ty,sizeof p.ty);
    Scope s, *outer = sc; open_scope(&s,p.rty,-1);            /* block() makes the nesting 0 */
    size_t entry = len, fr = prologue(); int n = p.count;
    for (int i=0;i<n;i++) new_var(p.s[i],p.n[i],p.ty[i]);
    if (n) { if (p.ty[n-1]==FLOAT) fstore(n-1); else store(n-1); }   /* the last one arrives in rax or xmm0 */
    for (int i=0;i<n-1;i++) {                                 /* the others were pushed */
        int r = R(i), f = r>=0 && p.ty[i]==FLOAT;
        if (f) { E("\xf2\x44\x0f\x10"); eb(0x85|(r&7)<<3); }
        else op3(0x48|(r<0 ? 0 : (r>>3)<<2), 0x8b, 0x85|(r<0 ? 0 : (r&7)<<3));
        e32(16 + 8*(n-2-i));
        if (r<0) store(i);
    }
    block();
    E("\x31\xc0\x66\x0f\xef\xc0");                            /* fall off the end: 0 */
    finish(fr); sc = outer;
    F->text = text; F->tlen = blockend-text; F->line = at; F->fixed = fixed;
    if (first && !lib) { F->home = text-(char*)TEXT_BASE; F->hlen = F->tlen; }
    F->defined = 1; tab[f] = CODE_BASE + entry;               /* nothing runs while a unit compiles, and rollback() can undo it */
}

/* The top-level code of a unit starts at its first statement; later definitions are jumped over. */
static size_t top_at, top_frame;
static void start_top(void) { if (!top_at) { top_at = len; top_frame = prologue(); } }
static void item(int top) {
    if (tk.t==K_FN || tk.t==K_FIXED || tk.t==K_STRUCT || tk.t==K_CONST || tk.t==K_CORE) {
        if (!top) die("definitions go at the top level");
        if (tk.t==K_CORE) { next(); die("this compiler is written in C, so a program cannot change it: use the one in orbit.orb"); }
        if (tk.t==K_CONST) constants();
        else if (tk.t==K_STRUCT) structure();
        else { size_t over = top_at ? jmp32("\xe9",1) : 0; function(); if (over) patch(over,len); }
    } else { if (top) start_top(); statement(); }
}
/* one statement or definition; with --force a broken one is reported and skipped */
static void guarded(int top) {
    if (!force) { item(top); return; }
    void *here[5], **outer = recover; Scope *scope = sc;
    const char *s0 = src; Token t0 = tk; size_t len0 = len, rets0 = sc->rets, top0 = top_at;
    int line0 = line, err0 = errline, prev0 = prevline;
    int vars0 = sc->n, ni0 = sc->ni, nf0 = sc->nf, nest0 = sc->nest;
    recover = here;
    if (!__builtin_setjmp(here)) { item(top); recover = outer; return; }
    show();
    recover = outer; sc = scope; sc->n = vars0; sc->ni = ni0; sc->nf = nf0; sc->nest = nest0; sc->rets = rets0;
    waiting[0] = waiting[1] = 0; rewind_to(len0); top_at = top0;
    src = s0; tk = t0; line = line0; errline = err0; prevline = prev0;
    int depth = 0, was = problems;
    do {                                                      /* skip the line and any block it opens */
        if (isop("{")) depth++;
        if (isop("}")) { if (!depth && !top) break; if (depth) depth--; }
        next();
    } while (tk.t!=T_EOF && (errline==err0 || depth>0));
    problems = was;
    if (top) start_top();
    warn_code("skipped a broken statement", err0);
}

/* The library: Orbit source for what strings need. A function is compiled into a program
   when the program first uses it. */
static const char library[] =
"fn cat(a: str, b: str) -> str {\n"
"  n = len(a) m = len(b) p = alloc(n + m + 9) + 8\n"
"  poke(p - 8, n + m)\n"
"  copy(p, addr(a), n) copy(p + n, addr(b), m)\n"
"  ret str_at(p)\n"
"}\n"
"fn copy(to, from, n) {\n"
"  i = 0\n"
"  while i + 8 <= n { poke(to + i, peek(from + i)) i = i + 8 }\n"
"  while i < n { poke8(to + i, peek8(from + i)) i = i + 1 }\n"
"}\n"
"fn cmp(a: str, b: str) {\n"
"  n = len(a) m = len(b) k = n i = 0\n"
"  if m < k { k = m }\n"
"  while i < k && a[i] == b[i] { i = i + 1 }\n"
"  if i < k { ret a[i] - b[i] }\n"
"  ret n - m\n"
"}\n"
"fn slice(s: str, from, to) -> str {\n"
"  if to > len(s) { to = len(s) }\n"
"  if from < 0 { from = 0 }\n"
"  if from >= to { ret \"\" }\n"
"  ret str(addr(s) + from, to - from)\n"
"}\n"
"fn search(s: str, t: str, from) {\n"
"  if from < 0 { from = 0 }\n"
"  m = len(t) last = len(s) - m\n"
"  while from <= last {\n"
"    i = 0\n"
"    while i < m && s[from + i] == t[i] { i = i + 1 }\n"
"    if i == m { ret from }\n"
"    from = from + 1\n"
"  }\n"
"  ret -1\n"
"}\n"
"fn num(s: str) {\n"
"  i = 0 n = 0 end = len(s)\n"
"  while i < end && (s[i] == 32 || s[i] == 10 || s[i] == 9) { i = i + 1 }\n"
"  minus = i < end && s[i] == 45\n"
"  if minus { i = i + 1 }\n"
"  while i < end && s[i] >= 48 && s[i] <= 57 { n = n * 10 + s[i] - 48 i = i + 1 }\n"
"  if minus { ret -n }\n"
"  ret n\n"
"}\n"
"fn argument(i) -> str {\n"
"  a = peek(0x40000018)\n"
"  if i < 0 || i >= peek(a) { ret str_at(0) }\n"
"  p = peek(a + 8 + i * 8) n = 0\n"
"  while peek8(p + n) { n = n + 1 }\n"
"  ret str(p, n)\n"
"}\n";
static const char *main_text;                                 /* the first unit */
static void source_hook(void);
static void library_fn(int f) {
    const char *name = fns[f].name, *p = library; int nl = fns[f].nlen;
    if (nl==10 && same(name,"own_source",10)) {               /* what source() calls: without rewrites, the text is a constant */
        fns[f].defined = 1; tab[f] = CODE_BASE+len;
        if (carries || !first) source_hook();
        else {
            size_t n = strlen(main_text); if (nlit+n+32 >= LIT_CAP) die("program too large");
            char *at = (char*)LIT_BASE+nlit+8; memcpy(at,main_text,n); movimm(lit_end(at,at+n));
        }
        eb(0xc3); return;
    }
    while (!(same(p,"fn ",3) && same(p+3,name,nl) && p[3+nl]=='(')) { while (*p && *p++!='\n'); if (!*p) die("internal: no library function '%.*s'", nl, name); }
    lib = 1; src = p; line = 1; next(); function(); lib = 0;
}

/* Compile a unit; returns where its top-level code starts, 0 if it has none. */
static size_t unit(const char *text) {
    Scope top; open_scope(&top,-1,0); top_at = 0;
    src = text; line = errline = 1; next();
    while (tk.t!=T_EOF) guarded(1);
    if (top_at) finish(top_frame);
    for (int i=base.nstruct;i<nstruct;i++) structs[i].done = 1;   /* one that --force skipped has no fields, for good */
    for (int i=base.nfn;i<nfn;i++) if (!fns[i].defined) {     /* a library function may add more of them */
        if (fns[i].lib) { library_fn(i); continue; }
        errline = fns[i].line;
        if (!force) die("function '%.*s' is never defined", fns[i].nlen, fns[i].name);
        warn("repaired: '%.*s' is never defined, calls to it return 0", fns[i].nlen, fns[i].name);
        tab[i] = CODE_BASE + len; fns[i].defined = 1; fns[i].text = ""; fns[i].tlen = 0;
        warn_code("called a missing function", fns[i].line);
        E("\x31\xc0\x66\x0f\xef\xc0\xc3");
    }
    sc = NULL; return top_at;
}
/* Skip to behind the '}' that belongs to the '{' in the current token. */
static void skip_block(void) {
    for (int depth=1;*src && depth;src++) {
        if (*src=='\n') line++;
        else if (*src=='{') depth++;
        else if (*src=='}') depth--;
        else if (*src=='#') { while (src[1] && src[1]!='\n') src++; }
        else if (*src=='\'') { int c; const char *p = quoted(src,&c); if (p) src = p-1; }   /* '{' is not a brace */
        else if (*src=='"') {
            for (src++;*src && *src!='"';src++) { if (*src=='\\' && src[1]) src++; if (*src=='\n') line++; }
            if (!*src) return;
        }
    }
}
/* Definitions may come in any order. Compiling in order works for most units and costs
   nothing extra, so only when that fails is this run first: it learns the name of every
   struct, then their fields, then every signature and "$x: type". Mistakes are left for
   the real pass to report. */
static void learn(int pass) {
    if (tk.t==K_STRUCT && pass==1) structure();
    else if (tk.t==K_STRUCT && pass==0) {
        next(); if (tk.t==T_ID && find_struct(tk.s,tk.n)<0 && nstruct<MAXSTRUCT) structs[nstruct++] = (Struct){.name=tk.s,.nlen=tk.n};
    } else if (tk.t==K_FN && pass==2) {
        next(); const char *name = tk.s; int nl = tk.n; if (tk.t!=T_ID) return;
        next(); Params p; signature(&p); Fn *F = &fns[fn_slot(name,nl)];
        if (F->arity<0 && !F->defined) { F->arity = p.count; F->rty = p.rty; memcpy(F->pty,p.ty,sizeof p.ty); }
    } else if (tk.t==K_CONST) constants();                    /* one may be made of another: three passes, three chances */
    else if (tk.t==T_GLO && pass==2) {
        Token name = tk; int at = errline; next(); if (!isop(":")) return;
        next(); int ty = type_name(); tk = name; global(ty,at);
    }
}
static void hoist(const char *text) {
    int was = quiet; quiet = 1; void **outer = recover; Scope none; open_scope(&none,-1,0);
    for (int pass=0;pass<3;pass++) {
        src = text; line = errline = 1; next();
        while (tk.t!=T_EOF) {
            void *here[5]; const char *s = src; int l = line, el = errline, had = nfn; Token t = tk;
            recover = here; if (!__builtin_setjmp(here)) learn(pass);
            if (t.t==K_CONST) drop_names(had);                /* its value may mention names that nothing is known about yet */
            recover = outer; src = s; line = l; errline = el; tk = t; rewind_to(base.len); waiting[0] = waiting[1] = 0;
            if (isop("{")) skip_block();
            next();
        }
    }
    quiet = was; sc = NULL;
}
/* 0 and the start of the top-level code; or an error code, with everything as it was before */
static int attempt(const char *text, int first_hoist, size_t *entry) {
    void *here[5]; recover = here;
    begin_unit(); waiting[0] = waiting[1] = 0;
    if (!__builtin_setjmp(here)) { if (first_hoist) hoist(text); *entry = unit(text); recover = NULL; msg[0] = 0; return 0; }
    recover = NULL; lib = 0; sc = NULL; quiet = 0; rollback(); return errcode;
}
static int compile(const char *text, size_t *entry) {
    int e = attempt(text,force,entry);
    return e && !force ? attempt(text,1,entry) : e;
}

/* ---------- memory and files ---------- */
enum { R_CODE, R_TAB, R_LIT, R_FNS, R_STRUCT, R_CONST, R_TEXT, R_HASH, R_UNDO, R_STACK, NREGION, STORED = R_HASH };
static const struct { uint64_t at; size_t cap; int prot, elf; } region[NREGION] = {   /* prot: 1 read, 2 write, 4 execute; elf: 4 r, 2 w, 1 x */
    {CODE_BASE, CODE_CAP, 7, 5}, {TAB_BASE, MAXFN*8UL, 3, 6}, {LIT_BASE, LIT_CAP, 3, 6},
    {FNS_BASE, MAXFN*sizeof(Fn), 3, 6}, {STR_BASE, MAXSTRUCT*sizeof(Struct), 3, 6},
    {CONST_BASE, MAXCONST*sizeof(Const), 3, 6}, {TEXT_BASE, TEXT_CAP, 3, 6},
    {HASH_BASE, MAXPLACES*sizeof(int), 3, 0}, {UNDO_BASE, MAXFN*sizeof(Undo), 3, 0}, {STACK_TOP-STACK_CAP, STACK_CAP, 3, 0},
};
static size_t used(int r) {
    switch (r) {
    case R_CODE: return len;           case R_TAB: return 8UL*nfn;                    case R_LIT: return nlit;
    case R_FNS: return nfn*sizeof(Fn); case R_STRUCT: return nstruct*sizeof(Struct);  case R_CONST: return nconst*sizeof(Const);
    case R_TEXT: return ntext;
    }
    return 0;
}
#define PAGE(n) (((n)+0xfff) & ~0xfffUL)
enum { FIXED = 0x10, NOREPLACE = 0x100000 };
static int map(int r, size_t from, int how) {                 /* zeroed, private, and only paid for when touched */
    uint64_t at = region[r].at+from; size_t n = region[r].cap-from;
    return !n || sys(SYS_mmap, at, n, region[r].prot, 0x4022|how, -1, 0) == (long)at;
}
static const char *errtext(long e) {
    static char other[32];
    switch (-e) {
    case 1: return "Operation not permitted";   case 2: return "No such file or directory"; case 13: return "Permission denied";
    case 5: return "Input/output error";        case 11: return "Resource temporarily unavailable"; case 12: return "Cannot allocate memory";
    case 17: return "File exists";              case 20: return "Not a directory";          case 21: return "Is a directory";
    case 26: return "Text file busy";           case 27: return "File too large";           case 28: return "No space left on device";
    case 30: return "Read-only file system";    case 40: return "Too many levels of symbolic links";
    }
    snprintf(other,sizeof other,"error %d",(int)-e); return other;
}
static long put(int fd, const void *p, size_t n) {            /* all of it; 0 or a negative error number */
    while (n) { long w = S3(SYS_write,fd,p,n); if (w==-4) continue; if (w<=0) return w ? w : -28; p = (const char*)p+w; n -= w; }
    return 0;
}

/* ---------- ELF writer ---------- */
extern char __ehdr_start[], __bss_start[], _end[];            /* the compiler itself, as the linker laid it out */
typedef struct { uint32_t type, flags; uint64_t off, vaddr, paddr, filesz, memsz, align; } Ph;
static void asleep(void);
/* Code, call table and constants. A program that rewrites itself also gets the compiler,
   its tables and its own source, each at the address it has right now. */
static long write_elf(int fd, size_t start) {
    uint8_t *h = code; uint16_t two=2, mach=62, ehsz=64, phsz=56, phn=0; uint32_t one=1; uint64_t entry=CODE_BASE+start, phoff=64;
    Ph ph[16]; size_t off = 0; long e;
    #define SEGMENT(fl,at,n) (ph[phn++] = (Ph){1,(fl),0,(at),(at),(n),(n),0x1000})
    for (int r=0;r<(carries ? STORED : R_LIT+1);r++) if (used(r)) SEGMENT(region[r].elf,region[r].at,used(r));
    if (carries) {
        asleep();
        const Ph *me = (const Ph*)(__ehdr_start + *(uint64_t*)(__ehdr_start+32)); int n = *(uint16_t*)(__ehdr_start+56);
        for (int i=0;i<n;i++) if (me[i].type==1) { uint64_t from = me[i].vaddr & ~0xfffUL; SEGMENT(me[i].flags,from,me[i].vaddr+me[i].memsz-from); }
    }
    for (int i=0;i<phn;i++) { ph[i].off = off; off += PAGE(ph[i].filesz); }
    _Static_assert(64+sizeof ph <= HEADER, "header too small");
    memset(h,0,HEADER); memcpy(h,"\x7f" "ELF\2\1\1",8);
    memcpy(h+16,&two,2); memcpy(h+18,&mach,2); memcpy(h+20,&one,4); memcpy(h+24,&entry,8);
    memcpy(h+32,&phoff,8); memcpy(h+52,&ehsz,2); memcpy(h+54,&phsz,2); memcpy(h+56,&phn,2); memcpy(h+64,ph,phn*sizeof *ph);
    static const char zero[0x1000];
    for (int i=0;i<phn;i++) {
        if ((e = put(fd,(void*)ph[i].vaddr,ph[i].filesz))) return e;
        if (i+1<phn && (e = put(fd,zero,PAGE(ph[i].filesz)-ph[i].filesz))) return e;
    }
    return 0;
}

/* ---------- a program that rewrites itself ---------- */
/* An answer comes back in rax (0 or an error code) and rdx (top-level code to run, or 0). */
typedef struct { long code; uint64_t entry; } Answer;
static Answer refuse(int e, const char *fmt, ...) { va_list ap; va_start(ap,fmt); vsnprintf(msg,sizeof msg,fmt,ap); va_end(ap); return (Answer){e,0}; }
static int awake, image, trying;                              /* tables ready for a new unit; started from a built binary; inside a trial */
static int main_fns, main_structs, main_consts;               /* what existed after the first unit */

/* The file this program came from: the source for `run`, the executable for a built binary. */
typedef struct { char path[4000]; int64_t id[5]; int mode, uid, gid; } Origin; static Origin own;
static long identify(int fd, volatile int64_t *id) {          /* tells two versions of a file apart. 0, or a negative error number */
    int64_t st[18] = {0}; long e = S3(SYS_fstat,fd,st,0);
    id[0] = st[0]; id[1] = st[1]; id[2] = st[6]; id[3] = st[11]; id[4] = st[12]; return e;     /* device, inode, size, time of last change */
}
static int mode(int fd) { int32_t st[36] = {0}; S3(SYS_fstat,fd,st,0); return st[6]; }
static void origin(int fd, const char *name) {                /* full path without symbolic links, so a later chdir does not matter */
    char link[32]; snprintf(link,sizeof link,"/proc/self/fd/%d",fd);
    long n = S3(SYS_readlink,link,own.path,sizeof own.path-1);
    if (n<=0) {                                               /* no /proc: work it out from the name */
        n = *name=='/' ? 0 : S3(SYS_getcwd,own.path,sizeof own.path-1,0); if (n<0) n = 0;
        if (n) own.path[n-1] = '/';
        if (n+strlen(name) < sizeof own.path) { memcpy(own.path+n,name,strlen(name)); n += strlen(name); } else n = 0;
    }
    own.path[n] = 0; identify(fd,own.id);
    if (n>10 && same(own.path+n-10," (deleted)",10) && S3(SYS_access,own.path,0,0)<0) own.path[n-10] = 0;   /* another copy has replaced the file since */
    int32_t st[36] = {0}; S3(SYS_fstat,fd,st,0); own.mode = st[6] & 0777; own.uid = st[7]; own.gid = st[8];
    if ((st[6] & 0170000)!=0100000) own.path[0] = 0;          /* only a regular file can be replaced */
}
/* The first thing a built binary that carries the compiler does, on the process's own stack. */
static void boot(long *sp) {
    if (!map(R_STACK,0,FIXED|NOREPLACE)) { complain("orbit: cannot reserve memory\n"); quit(1); }
    const char *name = ""; sp += *sp+2; while (*sp++); for (;*sp;sp += 2) if (*sp==31) name = (char*)sp[1];   /* behind argv and envp: AT_EXECFN */
    long fd = S3(SYS_open,"/proc/self/exe",0x80000,0); if (fd<0) fd = S3(SYS_open,name,0x80000,0);
    if (fd>=0) { origin(fd,name); S1(SYS_close,fd); }
}
/* A built binary starts with the tables as `build` left them. Before the first rewrite,
   make room behind them and rebuild the name index. */
static int wake(void) {
    if (awake) return 1;
    for (int r=0;r<R_STACK;r++) if (!map(r,PAGE(used(r)),FIXED|NOREPLACE)) {
        while (r--) S3(SYS_munmap,region[r].at+PAGE(used(r)),region[r].cap-PAGE(used(r)),0);   /* another time there may be room for all */
        refuse(0,"cannot reserve memory for a rewrite"); return 0;
    }
    len = PAGE(len); nlit = PAGE(nlit);                       /* code came in pages that cannot be written */
    enter_all(); return awake = 1;
}
static Answer rewrite_now(const char *s) {
    if (!wake()) return (Answer){E_SYSTEM,0};
    size_t n = s ? *(int64_t*)(s-8) : 0, entry; int force0 = force; unit_text = ntext;
    if (n >= TEXT_CAP-ntext-16) return refuse(E_LIMIT,"the source is too large");
    for (size_t i=0;i<n;i++) if (!s[i]) return refuse(E_SYNTAX,"the source contains a zero byte");
    char *t = (char*)TEXT_BASE+ntext; memcpy(t,s,n); t[n] = 0; ntext += n+1;
    force = 0; int e = compile(t,&entry); force = force0;     /* --force is for files; a rewrite is all or nothing */
    if (e) { ntext = unit_text; return (Answer){e,0}; }
    msg[0] = 0; return (Answer){0, entry ? CODE_BASE+entry : 0};
}
/* undo(): takes back the latest rewrite that is still in place, as if it had never been, and says how many there were.
   0 if there is none, or if its code is still running: then one of the calls under way returns into it.
   Values stay, and so do its strings. */
static long undo_unit(const uint64_t *sp) {
    const uint64_t *end = *(const uint64_t**)(TAB_BASE+8*ARGS); int i = nundo;
    while (i>undo_floor && undo[i-1].f>=0) i--;
    if (i<=undo_floor) return 0;
    for (const uint64_t *bp=sp-2,*low=0; bp>low && bp<end; low=bp,bp=(const uint64_t*)*bp)      /* rt_ccall has the lowest frame */
        if (bp[1]-CODE_BASE >= undo[i-1].marks.len && bp[1]-CODE_BASE < len) return 0;
    size_t lit = nlit; rollback(); nlit = lit; ntext = base.ntext; msg[0] = 0; return depth+1-floor_depth;
}

/* Try before adopting. A child process, a copy of the whole program, installs the
   candidate and evaluates the check. Whatever it does to memory is lost with it. */
typedef struct { int state, code; char msg[sizeof msg]; int64_t id[5], secret; } Verdict;
enum { V_NONE, V_REFUSED, V_TRYING, V_PASSED, V_FAILED };
static volatile Verdict *verdict; static long verdict_of;     /* a page shared with the child, and the process it belongs to */
/* An answer only counts with the secret, which the child takes away first: it goes from there to
   the right end of the work, and nowhere else. So a wrong candidate that happens to jump into
   report_back() has said nothing. */
static int64_t secret, now(void);                             /* negative */
static int64_t take_secret(void) { int64_t s = secret; secret = 0; return s; }
static int answer(void) { int s = verdict->state; return s!=V_NONE && verdict->secret!=secret ? V_TRYING : s; }
/* The child has no exit signal, so the program itself never sees it: not in a SIGCHLD handler, not in wait(). */
static long split(void) {
    long me = S1(SYS_getpid,0);                               /* if the program itself has forked, each process needs a page of its own */
    if (!verdict || verdict_of!=me) { long p = sys(SYS_mmap,0,4096,3,0x21,-1,0); if (p<0 && p>-4096) return p; verdict = (Verdict*)p; verdict_of = me; }
    verdict->state = V_NONE; verdict->id[1] = 0; secret = now() | INT64_MIN; long pid = S1(SYS_clone,0);
    if (!pid) { S3(SYS_prctl,1,9,0); if (S1(SYS_getppid,0)!=me) quit(0); }   /* die together with the parent */
    return pid;
}
static int64_t now(void) { int64_t t[2]; S3(SYS_time,1,t,0); return t[0]*1000000000 + t[1]; }
static int await(long pid, long ms, int *status) {            /* 1 if it had to be killed for being late; ms<0: no limit */
    int64_t end = now() + (ms>1000000000 ? 1000000000 : ms)*1000000, nap[2] = {0,40000};
    for (;;) {
        long r = S4(SYS_wait4,pid,status,ms<0 ? 0x40000000 : 0x40000001,0);   /* __WALL, WNOHANG */
        if (r==pid || (r<0 && r!=-4)) return 0;
        if (r==0 && now()>=end) { S3(SYS_kill,pid,9,0); while (S4(SYS_wait4,pid,status,0x40000000,0)==-4) ; return 1; }
        if (r==0) { S3(SYS_nanosleep,nap,0,0); if (nap[1]<1000000) nap[1] += nap[1]/4; }
    }
}
/* A trial may compute, allocate and read files. A system call that could reach outside of it ends it. */
static int isolate(void) {
    long fd = S3(SYS_open,"/dev/null",2,0);
    for (int i=0;i<3;i++) if (fd<0 || S3(SYS_dup2,fd,i,0)<0) S1(SYS_close,i);
    if (S3(SYS_close_range,3,~0U,0)<0) for (int i=3;i<4096;i++) S1(SYS_close,i);
    /* 1 GB more memory than now: find the limit that just allows that */
    int64_t old[2], lim[2], lo = 0, hi; S4(SYS_prlimit,0,9,0,old); lim[1] = old[1]; hi = old[0]<0 || old[0]>1L<<46 ? 1L<<46 : old[0];
    while (hi-lo > 1<<25) {
        lim[0] = lo+(hi-lo)/2; S4(SYS_prlimit,0,9,lim,0);
        long p = sys(SYS_mmap,0,1L<<30,0,0x4022,-1,0);
        if (p<0 && p>-4096) lo = lim[0]; else { S3(SYS_munmap,p,1L<<30,0); hi = lim[0]; }
    }
    lim[0] = lim[1] = hi; S4(SYS_prlimit,0,9,lim,0);
    S3(SYS_prctl,4,0,0);                                      /* no core dump */
    struct { uint16_t op; uint8_t yes, no; uint32_t k; } f[64]; int c = 0;
    enum { LOAD = 0x20, EQ = 0x15, GT = 0x25, ANY = 0x45, END = 0x06 }; const uint32_t OK = 0x7fff0000, KILL = 0x80000000;
    #define F(o,v,y,n) (f[c].op = (o), f[c].k = (v), f[c].yes = (y), f[c++].no = (n))
    F(LOAD,4,0,0); F(EQ,0xc000003e,1,0); F(END,KILL,0,0); F(LOAD,0,0,0);
    static const uint16_t fine[] = {SYS_read,SYS_close,4,SYS_fstat,8,SYS_mmap,SYS_mprotect,SYS_munmap,12,13,15,17,131,SYS_nanosleep,SYS_getpid,SYS_exit,96,201,SYS_time,SYS_exit_group,318};
    for (size_t i=0;i<sizeof fine/sizeof *fine;i++) { F(EQ,fine[i],0,1); F(END,OK,0,0); }
    F(EQ,SYS_write,0,4); F(LOAD,16,0,0); F(GT,2,1,0); F(END,OK,0,0); F(END,KILL,0,0);          /* printing, into /dev/null */
    F(EQ,SYS_open,0,4);  F(LOAD,24,0,0); F(ANY,0x400643,1,0); F(END,OK,0,0); F(END,KILL,0,0);  /* open for reading */
    F(EQ,257,0,4);       F(LOAD,32,0,0); F(ANY,0x400643,1,0); F(END,OK,0,0); F(END,KILL,0,0);
    F(END,KILL,0,0);                                          /* everything else, x32 numbers included */
    struct { uint16_t n; void *f; } prog = {c,f};
    return S3(SYS_prctl,38,1,0)==0 && S3(SYS_prctl,22,2,&prog)==0;
}
static void report_back(int64_t secret, int state, int e) {    /* the last thing a child does */
    S3(SYS_mprotect,verdict,4096,3); verdict->code = e; for (size_t i=0;i<sizeof msg;i++) verdict->msg[i] = msg[i];
    verdict->secret = secret; verdict->state = state; quit(0);
}
static Answer trial_begin(const char *s) {                    /* the secret in the child; in the parent, the child's number for trial_end, or 0 */
    if (trying) { refuse(0,"a trial cannot start another trial"); return (Answer){0,0}; }
    if (!wake()) return (Answer){0,0};
    long pid = split(); if (pid<0) { refuse(0,"cannot start a trial: %s", errtext(pid)); return (Answer){0,0}; }
    if (pid) return (Answer){pid,0};
    int64_t own_secret = take_secret(); trying = 1;
    if (!isolate()) { refuse(0,"cannot isolate a trial: this system has no seccomp filters"); report_back(own_secret,V_REFUSED,E_SYSTEM); }
    Answer a = rewrite_now(s); if (a.code) report_back(own_secret,V_REFUSED,a.code);
    undo_floor = nundo; floor_depth = depth;                  /* the candidate itself stays */
    verdict->state = V_TRYING; S3(SYS_mprotect,verdict,4096,1);   /* a stray write must not look like a verdict */
    a.code = own_secret; return a;
}
static void trial_verdict(long ok, int64_t secret) { report_back(secret,ok ? V_PASSED : V_FAILED,0); }
static const char *signal_text(int sig) {
    switch (sig) {
    case 4: return "illegal instruction"; case 7: case 11: return "bad memory address"; case 8: return "division by zero or overflow";
    case 9: return "killed by the system"; case 31: return "a system call that is not allowed in a trial";
    }
    return "signal";
}
static Answer trial_end(long ms, long pid, const char *s) {
    if (!pid) return (Answer){E_SYSTEM,0};
    int st = 0, late = await(pid,ms<0 ? 0 : ms,&st), sig = st&0x7f, code = st>>8&255, state = answer();
    if (state==V_PASSED) return rewrite_now(s);               /* the same source in the same state gives the same code */
    if (state==V_REFUSED) { for (size_t i=0;i<sizeof msg;i++) msg[i] = verdict->msg[i]; msg[sizeof msg-1] = 0; return (Answer){verdict->code,0}; }
    if (state==V_FAILED) return refuse(E_WRONG,"the check did not hold");
    if (late) return refuse(E_SLOW,"still running after %d ms", (int)ms);
    const char *who = state==V_NONE ? "compiling the candidate" : "the candidate";
    if (sig) return refuse(E_CRASH,"%s crashed: %s (signal %d)", who, signal_text(sig), sig);
    return refuse(E_CRASH,"%s ended the process with exit code %d%s", who, code, code==70 ? " (out of memory)" : "");
}

/* A copy in the program's own heap. */
static const char *keep(const char *p, long n) {
    const char *r; asm volatile("call *%[f]" : "=a"(r), "+S"(p), "+d"(n) : [f]"b"(CODE_BASE+rt_keep) : "rcx","rdi","r8","r9","r10","r11","memory","cc");
    return r;
}
/* The source of the whole program as it is now: the original text with every rewritten
   function in the place of the one it replaced, then whatever rewrites added. It is put
   together behind the texts in use. */
static char *program_text(size_t *size) {
    char *out = (char*)TEXT_BASE+ntext, *d = out, *end = (char*)TEXT_BASE+TEXT_CAP-4096; const char *from = main_text;
    #define ADD(p,n) do { size_t n_ = (n); if (n_ > (size_t)(end-d)) return NULL; memcpy(d,(p),n_); d += n_; } while (0)
    if ((MAXFN-nundo)*sizeof(Undo) < nfn*sizeof(int)) drop_notes(nundo);
    int *v = (int*)(undo+nundo), n = 0;                       /* behind the notes */
    for (int f=FIRSTFN;f<nfn;f++) if (fns[f].hlen && fns[f].text!=(char*)TEXT_BASE+fns[f].home) v[n++] = f;
    for (int gap=n/2;gap;gap/=2) for (int i=gap;i<n;i++) {    /* in the order of the text */
        int f = v[i], j = i; for (;j>=gap && fns[v[j-gap]].home>fns[f].home;j-=gap) v[j] = v[j-gap];
        v[j] = f;
    }
    for (int i=0;i<n;i++) {
        const Fn *F = &fns[v[i]]; const char *at = (char*)TEXT_BASE+F->home;
        ADD(from,at-from); ADD(F->text,F->tlen); from = at+F->hlen;
    }
    ADD(from,strlen(from));
    if (d>out && d[-1]!='\n') ADD("\n",1);
    for (int i=main_consts;i<nconst;i++) { ADD("const ",6); ADD(consts[i].text,consts[i].tlen); ADD("\n",1); }
    for (int i=main_structs;i<nstruct;i++) { ADD(structs[i].text,structs[i].tlen); ADD("\n",1); }
    for (int f=FIRSTFN;f<nfn;f++) {
        const Fn *F = &fns[f]; int ty = F->rty;
        if (F->defined==1 && !F->lib && !F->builtin && !F->hlen && F->tlen) { ADD(F->text,F->tlen); ADD("\n",1); }
        else if (F->defined==GLOBAL && ty!=INT && !F->fixed && (n || f>=main_fns)) {   /* its first assignment may be gone */
            ADD(F->name,F->nlen); ADD(": ",2);
            if (ty>=STRUCT) ADD(structs[ty-STRUCT].name,structs[ty-STRUCT].nlen); else if (ty==STR) ADD("str",3); else ADD("float",5);
            ADD("\n",1);
        }
    }
    *d = 0; *size = d-out; return out;
}
static const char *source(const char *name, long given) {     /* source("name"), or source() for the whole program */
    if (!wake()) return keep("",0);
    if (!given) { size_t n = 0; char *t = program_text(&n); return keep(t ? t : "",n); }
    int n = name ? *(int64_t*)(name-8) : 0, f = fn_find(name,n), k = f<0 ? find_struct(name,n) : -1;
    if (k>=0) return keep(structs[k].text,structs[k].tlen);
    return f<0 || fns[f].builtin || fns[f].defined!=1 ? keep("",0) : keep(fns[f].text,fns[f].tlen);
}
static const char *why(void) { return keep(msg,strlen(msg)); }
static void refused(void) { complain("orbit: rewrite refused: %s\n", msg); }
static long codesize(void) { wake(); return len-HEADER; }

/* A whole program from scratch: what `run`, `build` and save() all begin with. */
static void builtins(void);
static int program(const char *text, size_t *at) {
    line = errline = prevline = places = 1; keywords(); len = HEADER; nfn = FIRSTFN; builtins(); runtime(); awake = 1;
    main_text = text; first = 1; int e = compile(text,at); first = nundo = depth = 0; if (e) return e;
    main_fns = nfn; main_structs = nstruct; main_consts = nconst; return 0;
}
static size_t start_code(size_t at, int file) {               /* _start: keep the command line, call boot(rsp) and the top-level code; exit(0) */
    size_t start = len; if (uses_args || carries) { E("\x48\x89\x24\x25"); e32(TAB_BASE+8*ARGS); }   /* mov [slot],rsp */
    if (carries && file) { E("\x48\x89\xe7\xb8"); e32((uint32_t)(uintptr_t)boot); E("\xff\xd0"); }
    if (at) patch(jmp32("\xe8",1), at);
    E("\x31\xff\xb8\x3c\0\0\0\x0f\x05"); return start;
}
static void asleep(void) {                                    /* nothing in the file may depend on this process */
    awake = 0; places = 1; image = 1; verdict = NULL; verdict_of = 0; recover = NULL; sc = NULL; src = NULL; quiet = 0; trying = 0;
    memset(&own,0,sizeof own); memset(msg,0,sizeof msg); memset(&tk,0,sizeof tk);
}
/* Save the current version to the program's own file. The new file is written without a
   name, so an interrupted save leaves nothing behind, and it is complete on the disk
   before it takes the place of the old one in a single step. */
static long replace_file(const char *t, size_t n, size_t start) {
    char dir[sizeof own.path], tmp[sizeof own.path+32], link[32]; int64_t id[5], r = 0; long e = 0, slash = 0;
    Origin me = own; volatile Verdict *v = verdict;           /* write_elf() clears them for the copy in the file */
    long old = S3(SYS_open,own.path,0xa0000,0); if (old<0) return old;       /* O_CLOEXEC|O_NOFOLLOW */
    identify(old,id); S1(SYS_close,old);
    for (int i=0;i<5;i++) if (id[i]!=own.id[i]) return 1;
    for (long i=0;(dir[i] = own.path[i]);i++) if (dir[i]=='/') slash = i;
    dir[slash ? slash : 1] = 0; S3(SYS_getrandom,&r,8,0); for (int i=0;i<16;i++) link[i] = "0123456789abcdef"[r>>4*i&15];
    link[16] = 0; snprintf(tmp,sizeof tmp,"%s.%s.tmp",own.path,link);
    for (int named=0;named<2;named++) {                       /* with a name only where the file system knows no other way */
        long fd = named ? S3(SYS_open,tmp,0xa00c1,0600) : S3(SYS_open,dir,0x490001,0600);   /* O_WRONLY|O_CLOEXEC, O_CREAT|O_EXCL|O_NOFOLLOW or O_TMPFILE */
        if (fd<0) { e = fd; continue; }
        S3(SYS_fchown,fd,own.uid,own.gid); long m = S3(SYS_fchmod,fd,own.mode,0);
        e = t ? put(fd,t,n) : write_elf(fd,start); own = me; verdict = v; if (!e) e = S1(SYS_fsync,fd);
        if (!e) e = identify(fd,v->id);                       /* how the program will know its new file */
        if (!e && m && (mode(fd) & 07777)!=own.mode) e = m;   /* without this it might not be allowed to start */
        if (!e && !named) {
            snprintf(link,sizeof link,"/proc/self/fd/%d",(int)fd);
            if (sys(SYS_linkat,fd,(long)"",-100,(long)tmp,0x1000,0)<0 && sys(SYS_linkat,-100,(long)link,-100,(long)tmp,0x400,0)<0) { S1(SYS_close,fd); continue; }
        }
        S1(SYS_close,fd);                                     /* first: a file that is open for writing cannot be started */
        if (!e) e = S3(SYS_rename,tmp,own.path,0);
        if (e) { S1(SYS_unlink,tmp); return e; }
        fd = S3(SYS_open,dir,0x90000,0); return fd<0 ? fd : S1(SYS_fsync,fd);
    }
    return e;
}
static void save_child(void) {                                /* works on a copy, so the running program is not touched */
    int64_t own_secret = take_secret();
    size_t n = 0, at; char *t = program_text(&n); if (!t) { refuse(0,"the program is too large"); report_back(own_secret,V_REFUSED,E_LIMIT); }
    char *text = (char*)TEXT_BASE; memcpy(text,t,n+1);        /* from high to low, so overlapping is fine */
    Origin me = own; volatile Verdict *v = verdict; int f = force, i = image;
    memset(__bss_start,0,_end-__bss_start); asm volatile("" ::: "memory"); own = me; verdict = v; force = f; image = i;
    for (int r=0;r<R_STACK;r++) if (r!=R_TEXT && !map(r,0,FIXED)) { refuse(0,"cannot reserve memory to save"); report_back(own_secret,V_REFUSED,E_SYSTEM); }
    ntext = n+1; quiet = 1; int e = program(text,&at);        /* what is saved is what `build` would make of the source */
    if (e) { char m[sizeof msg]; memcpy(m,msg,sizeof m); refuse(0,"the saved program would not compile: %s", m); report_back(own_secret,V_REFUSED,e); }
    long r = image ? replace_file(NULL,0,start_code(at,1)) : replace_file(text,n,0);
    if (r) { if (r>0) refuse(0,"the file has changed since this program started"); else refuse(0,"cannot save: %s", errtext(r)); report_back(own_secret,V_REFUSED,E_SYSTEM); }
    msg[0] = 0; report_back(own_secret,V_PASSED,0);
}
static long save(void) {
    if (trying) return refuse(E_SYSTEM,"a trial cannot save").code;
    if (!wake()) return E_SYSTEM;
    if (own.path[0]!='/') return refuse(E_SYSTEM,"cannot tell which file this program came from").code;
    long pid = split(); if (!pid) save_child();
    if (pid<0) return refuse(E_SYSTEM,"cannot save: %s", errtext(pid)).code;
    int st = 0; await(pid,-1,&st);
    int64_t id[5]; int same_file = 1, state = answer(), ok = state==V_PASSED; long fd = ok ? -1 : S3(SYS_open,own.path,0xa0000,0);
    if (fd>=0) { identify(fd,id); S1(SYS_close,fd); for (int i=0;i<5;i++) same_file &= id[i]==verdict->id[i]; }
    if (ok || (fd>=0 && same_file)) for (int i=0;i<5;i++) own.id[i] = verdict->id[i];    /* the new file can be in place even if something failed after that */
    if (ok) { msg[0] = 0; return 0; }
    if (state!=V_REFUSED) return refuse(E_SYSTEM,"saving was interrupted").code;
    for (size_t i=0;i<sizeof msg;i++) msg[i] = verdict->msg[i];
    return verdict->code;
}

/* ---------- code that calls the compiler ---------- */
static void hook(void *fn) { carries = 1; calls++; eb(0xb9); e32((uint32_t)(uintptr_t)fn); patch(jmp32("\xe8",1), rt_ccall); }
static void enter_unit(void) { E("\x48\x85\xd2\x74\x04\x50\xff\xd2\x58"); }   /* test rdx,rdx; jz end; push rax; call rdx; pop rax */
/* rewrite SOURCE [try CHECK [within MS]]: 0 if the new source is in place, else an error code */
static int rewrite(void) {
    next(); if (expr()!=STR) die("rewrite needs a string of Orbit source");
    if (tk.t!=K_TRY) { E("\x48\x89\xc7"); hook(rewrite_now); enter_unit(); forget(); return INT; }
    next(); eb(0x50); size_t limit = jmp32("\xe9",1), check = len;       /* push rax; the check is written first but runs last */
    unguard(); eb(0x50); enter_unit(); forget(); int_expr(); E("\x48\x89\xc7\x5e"); hook(trial_verdict);   /* push rax: the secret; ... mov rdi,rax; pop rsi */
    label(limit); if (tk.t==K_WITHIN) { next(); int_expr(); } else movimm(1000);
    E("\x50\x48\x8b\x7c\x24\x08"); hook(trial_begin);                   /* push rax; mov rdi,[rsp+8] */
    E("\x48\x85\xc0"); patch(jmp32("\x0f\x88",2), check);              /* test rax,rax; js check: this is the copy */
    E("\x48\x89\xc6\x5f\x5a"); hook(trial_end); enter_unit(); forget(); return INT;   /* mov rsi,rax; pop rdi; pop rdx */
}
static const struct { const char *name; int min, max, rty; int16_t ty[3]; void *fn; } bi[] = {
    {"len",1,1,INT,{STR},0}, {"addr",1,1,INT,{STR},0}, {"cut",3,3,STR,{STR,INT,INT},0}, {"find",2,3,INT,{STR,STR,INT},0},
    {"source",0,1,STR,{STR},source}, {"why",0,0,STR,{0},why}, {"save",0,0,INT,{0},save}, {"codesize",0,0,INT,{0},codesize},
    {"arg",1,1,STR,{INT},0}, {"str_at",1,1,STR,{INT},0}, {"undo",0,0,INT,{0},undo_unit},
    {"safe",2,2,INT,{0},0}, {"crash",0,0,INT,{0},0},
};
/* safe(VALUE, OTHER): the value, or the other one if computing the first crashes */
static int survive(void) {
    want("("); calls++; size_t other = jmp32("\x48\x8d\x05",3); patch(jmp32("\xe8",1), rt_guard); forget();   /* lea rax,[other] */
    int ty = expr(); if (!isop(",")) die("safe takes 2 argument(s)");
    next(); E("\x8f\x04\x25"); e32(TAB_BASE+8*GUARD); E("\x48\x83\xc4\x68");      /* pop qword [guard]; add rsp,104 */
    size_t end = jmp32("\xe9",1); label(other); coerce(expr(),ty); want(")"); label(end); return ty;
}
static void source_hook(void) { E("\x31\xff\x31\xf6"); hook(source); }   /* xor edi,edi; xor esi,esi */
static void builtins(void) { for (size_t i=0;i<sizeof bi/sizeof *bi;i++) { Fn *F = &fns[fn_slot(bi[i].name,strlen(bi[i].name))]; F->builtin = i+1; F->defined = 1; } }
static int builtin(int f) {
    int i = fns[f].builtin-1; int16_t ty[MAXARG] = {0}; for (int k=0;k<3;k++) ty[k] = bi[i].ty[k];
    if (i==1) { next(); int t = expr(); want(")"); if (t==FLOAT) die("addr needs a string or a struct"); lc.end = 0; return INT; }   /* not a constant: the text could be anywhere */
    if (i==11) return survive();
    int n = args(ty,1);
    if (n<bi[i].min || n>bi[i].max) die("%s takes %d argument(s)", bi[i].name, bi[i].min);
    if (i==0) E("\x48\x85\xc0\x74\x04\x48\x8b\x40\xf8");      /* test rax,rax; jz end; mov rax,[rax-8]: a string never set is empty */
    else if (i==2) libcall("slice",3);
    else if (i==3) { if (n==2) E("\x50\x31\xc0"); libcall("search",3); }   /* push rax; xor eax,eax */
    else if (i==4 && !n) libcall("own_source",0);
    else if (i==8) { uses_args = 1; libcall("argument",1); }
    else if (i==9) lc.end = 0;                                /* str_at(p): what is at p is a string already, but not one that is known now */
    else if (i==10) { E("\x48\x89\xe7"); hook(undo_unit); }     /* mov rdi,rsp: the address behind this call will be just below */
    else if (i==12) { E("\x48\x8b\x04\x25"); e32(TAB_BASE+8*CRASH); }   /* mov rax,[crash] */
    else { E("\x48\x89\xc7\xbe"); e32(n); hook(bi[i].fn); }  /* mov rdi,rax; mov esi,n */
    return bi[i].rty;
}

/* ---------- the compiler as a program ---------- */
static long *args_from;                                       /* the command line of the program */
static uint64_t compile_file(long argc, char **argv) {        /* returns the code to run; `build` ends here */
    const char *file = NULL, *out = NULL; int ok = argc>2, rest = 0;
    int run = ok && strlen(argv[1])==3 && same(argv[1],"run",3), build = ok && strlen(argv[1])==5 && same(argv[1],"build",5);
    for (int i=2;i<argc;i++) {
        if (run && file) break;                               /* the rest is for the program */
        if (strlen(argv[i])==7 && same(argv[i],"--force",7)) force = 1;
        else if (argv[i][0]=='-' && argv[i][1]=='o' && !argv[i][2] && i+1<argc) out = argv[++i];
        else if (!file) { file = argv[i]; rest = i; }
        else ok = 0;
    }
    if (!ok || !file || (!run && !build) || (build && !out) || (run && out)) {
        complain("usage: orbit run [--force] FILE [ARGUMENTS] | orbit build [--force] FILE -o OUT\n"); quit(2);
    }
    long fd = S3(SYS_open,file,0x80000,0), n = fd; char *text = (char*)TEXT_BASE;
    while (fd>=0 && (n = S3(SYS_read,fd,text+ntext,TEXT_CAP-ntext-1)) > 0) ntext += n;
    if (n<0) { complain("%s: %s\n", file, errtext(n)); quit(1); }
    if (ntext >= TEXT_CAP-1) { complain("%s: %s\n", file, errtext(-27)); quit(1); }
    origin(fd,file); S1(SYS_close,fd); text[ntext++] = 0;
    size_t at; if (program(text,&at)) { show(); quit(1); }
    if (problems) complain("orbit: %d problem(s) reported above; the rest was compiled\n", problems);
    if (run) {                                                /* the program sees the command line as if it were the file */
        args_from = (long*)argv+rest-1; *args_from = argc-rest; return CODE_BASE+start_code(at,0);
    }
    fd = S3(SYS_open,out,0x80241,0755); long e = fd;          /* O_WRONLY|O_CREAT|O_TRUNC|O_CLOEXEC */
    if (fd>=0) e = write_elf(fd,start_code(at,1));
    if (e<0) { complain("%s: %s\n", out, errtext(e)); quit(1); }
    if ((mode(fd) & 0170000)==0100000) S3(SYS_fchmod,fd,0755,0);     /* not for /dev/stdout */
    quit(0);
}
__attribute__((used)) static void main_(long *sp) {
    for (int r=0;r<NREGION;r++) if (!map(r,0,FIXED|NOREPLACE)) { complain("orbit: cannot reserve memory\n"); quit(1); }
    uint64_t entry; long argc = *sp; char **argv = (char**)sp+1;
    asm volatile("mov %%rsp,%%rbx\n\tmov %[top],%%rsp\n\tcall *%[f]\n\tmov %%rbx,%%rsp"   /* compile on the compiler's own stack */
        : "=a"(entry), "+D"(argc), "+S"(argv) : [f]"r"(compile_file), [top]"r"(STACK_TOP) : "rbx","rcx","rdx","r8","r9","r10","r11","memory","cc");
    if (!carries) for (int r=R_FNS;r<NREGION;r++) S3(SYS_munmap,region[r].at,region[r].cap,0);   /* then the program is alone, as in a built binary */
    asm volatile("mov %0,%%rsp\n\tjmp *%1" :: "r"(args_from), "r"(entry)); __builtin_unreachable();
}
asm(".globl _start\n_start:\n\tmov %rsp,%rdi\n\tand $-16,%rsp\n\tcall main_\n");
