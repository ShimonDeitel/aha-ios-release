/* Orbit: source -> x86-64 machine code, no LLVM, no external assembler.
   orbit run file.orb            compile in memory and execute
   orbit build file.orb -o out   write a standalone Linux ELF (no libc)
   --force                       report broken statements, skip them, keep compiling */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <stdarg.h>
#include <setjmp.h>
#include <sys/mman.h>
#include <sys/stat.h>

#define CODE_BASE 0x10000000UL
#define CODE_CAP  (512UL<<20)
#define TAB_BASE  0x40000000UL
#define MAXFN     (1<<19)
#define MAXVAR    256
#define MAXARG    32

static uint8_t *code; static size_t len;
static uint64_t *tab;
static int aot;

/* value types: 0 = 64-bit integer, 1 = 64-bit float, 2+k = pointer to struct k */
enum { INT, FLOAT, STRUCT };
typedef struct { const char *name; int nlen, arity, defined, line; int16_t rty, pty[MAXARG]; } Fn;
#define MAXSTRUCT 4096
#define MAXFIELD  64
typedef struct { const char *name; int nlen, n; struct { const char *s; int n, ty; } f[MAXFIELD]; } Struct;
static Struct *structs; static int nstruct;
static Fn fns[MAXFN]; static int nfn = 2;   /* table slots 0 and 1 hold the heap cells */
static int hmap[MAXFN*2];

static const char *src; static int line = 1, errline = 1, prevline = 1;
static int force, problems;
static jmp_buf *recover;
static void report(const char *fmt, va_list ap) {
    fprintf(stderr, "orbit: line %d: ", errline); vfprintf(stderr, fmt, ap); fputc('\n', stderr);
    problems++;
}
static void warn(const char *fmt, ...) { va_list ap; va_start(ap, fmt); report(fmt, ap); va_end(ap); }
__attribute__((noreturn)) static void die(const char *fmt, ...) {
    va_list ap; va_start(ap, fmt); report(fmt, ap); va_end(ap);
    if (force && recover) longjmp(*recover, 1);
    exit(1);
}

/* ---------- lexer ---------- */
enum { T_EOF, T_NUM, T_FLT, T_STR, T_ID, T_OP,
       K_FN, K_IF, K_ELSE, K_WHILE, K_RET, K_PRINT, K_REWRITE,
       K_SYS, K_ALLOC, K_PEEK8, K_POKE8, K_PEEK, K_POKE,
       K_STRUCT, K_FLOAT, K_INT };
static const struct { const char *sym, *word; int tok; } kw[] = {
    {"函","fn",K_FN}, {"若","if",K_IF}, {"否","else",K_ELSE}, {"当","while",K_WHILE},
    {"返","ret",K_RET}, {"印","pt",K_PRINT}, {"改","rewrite",K_REWRITE},
    {"系","sys",K_SYS}, {"内","alloc",K_ALLOC}, {"取","peek8",K_PEEK8},
    {"存","poke8",K_POKE8}, {"读","peek",K_PEEK}, {"写","poke",K_POKE},
    {"型","struct",K_STRUCT}, {"浮","float",K_FLOAT}, {"整","int",K_INT},
};
typedef struct { int t; int64_t num; double flt; const char *s; int n; } Token;
static Token tk;

static int isid(char c) { return c=='_' || (c>='a'&&c<='z') || (c>='A'&&c<='Z') || (c>='0'&&c<='9'); }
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
    if (*src>='0' && *src<='9') {
        char *e; tk.num = (int64_t)strtoull(src, &e, 0); tk.t = T_NUM;
        if (*e=='.' && e[1]>='0' && e[1]<='9') { tk.flt = strtod(src, &e); tk.t = T_FLT; }
        src = e;
    } else if (*src=='"') {
        const char *p = ++src;
        while (*p && *p!='"') { if (*p=='\n') line++; p += (*p=='\\' && p[1]) ? 2 : 1; }
        if (!*p) {
            if (!force) die("unterminated string");
            line = errline; for (p = src; *p && *p!='\n'; p++) ;
            warn("repaired: closed the string at the end of the line");
            tk.t = T_STR; tk.s = src; tk.n = p-src; src = p; return;
        }
        tk.t = T_STR; tk.s = src; tk.n = p-src; src = p+1; return;
    } else if (isid(*src)) {
        while (isid(*src)) src++;
        tk.n = src-tk.s; tk.t = T_ID;
        for (size_t i=0;i<sizeof kw/sizeof *kw;i++)
            if ((int)strlen(kw[i].word)==tk.n && !memcmp(kw[i].word,tk.s,tk.n)) tk.t = kw[i].tok;
        return;
    } else if ((unsigned char)*src >= 0x80) {
        for (size_t i=0;i<sizeof kw/sizeof *kw;i++) {
            size_t n = strlen(kw[i].sym);
            if (!strncmp(src,kw[i].sym,n)) { src+=n; tk.t=kw[i].tok; tk.n=n; return; }
        }
        if (!force) die("unknown symbol");
        warn("repaired: ignored an unknown symbol");
        do src++; while (((unsigned char)*src & 0xc0) == 0x80);
        goto again;
    } else {
        static const char *two[] = {"==","!=","<=",">=","&&","||","<<",">>","->"};
        tk.t = T_OP;
        for (int i=0;i<9;i++) if (src[0]==two[i][0]&&src[1]==two[i][1]) { src+=2; tk.n=2; return; }
        src++;
    }
    tk.n = src-tk.s;
}
static int isop(const char *o) { return tk.t==T_OP && (int)strlen(o)==tk.n && !memcmp(o,tk.s,tk.n); }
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
static void eb(int b) { if (len >= CODE_CAP) die("program too large"); code[len++] = b; }
static void emit(const char *bytes, int n) { if (len+n >= CODE_CAP) die("program too large"); memcpy(code+len, bytes, n); len += n; }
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
static size_t rt_int, rt_str, rt_flt, rt_alloc, rt_ccall;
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
    patch(jmp32("\xe8",1), rt_str);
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
    patch(jmp32("\xe8",1), rt_str);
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
    /* rt_ccall: call the C function in rax(rdi, rsi). C may change xmm8-xmm13 and needs an
       aligned stack; Orbit code relies on the first and does not promise the second. */
    rt_ccall = len;
    E(
      "\x55\x48\x89\xe5\x48\x83\xec\x30\x48\x83\xe4\xf0\xf2\x44\x0f\x11"
      "\x04\x24\xf2\x44\x0f\x11\x4c\x24\x08\xf2\x44\x0f\x11\x54\x24\x10"
      "\xf2\x44\x0f\x11\x5c\x24\x18\xf2\x44\x0f\x11\x64\x24\x20\xf2\x44"
      "\x0f\x11\x6c\x24\x28\xff\xd0\xf2\x44\x0f\x10\x04\x24\xf2\x44\x0f"
      "\x10\x4c\x24\x08\xf2\x44\x0f\x10\x54\x24\x10\xf2\x44\x0f\x10\x5c"
      "\x24\x18\xf2\x44\x0f\x10\x64\x24\x20\xf2\x44\x0f\x10\x6c\x24\x28"
      "\xc9\xc3");
}

/* ---------- symbols ---------- */
static int fn_slot(const char *s, int n) {
    uint32_t h = 2166136261u; for (int i=0;i<n;i++) h = (h^(uint8_t)s[i])*16777619u;
    for (uint32_t i = h % (MAXFN*2);; i = (i+1) % (MAXFN*2)) {
        if (!hmap[i]) {
            if (nfn >= MAXFN) die("too many functions");
            char *c = malloc(n); memcpy(c,s,n);
            fns[nfn] = (Fn){.name=c,.nlen=n,.arity=-1,.line=errline}; hmap[i] = ++nfn; return nfn-1;
        }
        Fn *f = &fns[hmap[i]-1];
        if (f->nlen==n && !memcmp(f->name,s,n)) return hmap[i]-1;
    }
}
typedef struct {
    struct { const char *s; int n, ty, r, zero; } v[MAXVAR];
    int n, ni, nf, nest, rty; size_t rets;
} Scope;
static Scope *sc;
/* Variables live in registers while there are any left: integers in rbx r12-r15, floats
   in xmm8-xmm13. Every Orbit function preserves those, and a variable's stack slot holds
   the caller's copy of its register. Later variables live in their stack slots. */
enum { NREG = 5, NXMM = 6 };
static const uint8_t reg[NREG] = {3,12,13,14,15};
static int find_var(const char *s, int n) {
    for (int i=0;i<sc->n;i++) if (sc->v[i].n==n && !memcmp(sc->v[i].s,s,n)) return i;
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
    if (to==FLOAT && from!=FLOAT) {
        if (from>=STRUCT) die("a struct is not a number");
        to_float(0);
    } else if (to!=FLOAT && from==FLOAT) die("this needs an integer, not a float; convert with int(x)");
    else if (from>=STRUCT && to>=STRUCT && from!=to) die("this is a different struct type");
}
static int expr(void);
static void int_expr(void) { coerce(expr(), INT); }

static void to_rcx(Spill s, size_t mid);
static int find_struct(const char *s, int n) {
    for (int i=0;i<nstruct;i++) if (structs[i].nlen==n && !memcmp(structs[i].name,s,n)) return i;
    return -1;
}
static int type_name(void) {
    int ty = INT;
    if (tk.t==K_FLOAT) ty = FLOAT;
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
        int to = pty ? pty[n] : INT; coerce(expr(),to); n++;
        int more = isop(",");
        if (more || !keep) push(to);
        if (!more) break;
        next();
    }
    want(")");
    return n;
}
static void arity(int n, int need, const char *what) { if (n!=need) die("%s takes %d argument(s)", what, need); }

static int atom(void) {
    int t = tk.t;
    if (t==T_NUM) { constant(tk.num); next(); return INT; }
    if (t==T_FLT) { int64_t b; memcpy(&b,&tk.flt,8); fc.at = len; movimm(b); from_bits(FLOAT); fc.end = len; fc.bits = b; next(); return FLOAT; }
    if (eat("(")) { int ty = expr(); want(")"); return ty; }
    if (t==K_FLOAT) { next(); want("("); int ty = expr(); want(")"); coerce(ty,FLOAT); return FLOAT; }
    if (t==K_INT)   { next(); want("("); int ty = expr(); want(")"); if (ty==FLOAT) E("\xf2\x48\x0f\x2c\xc0"); return INT; }
    if (t==K_PEEK8) { next(); arity(args(0,1),1,"peek8"); E("\x48\x0f\xb6\x00"); return INT; }
    if (t==K_PEEK)  { next(); arity(args(0,1),1,"peek");  E("\x48\x8b\x00"); return INT; }
    if (t==K_POKE8) { next(); arity(args(0,1),2,"poke8"); E("\x59\x88\x01"); return INT; }
    if (t==K_POKE)  { next(); arity(args(0,1),2,"poke");  E("\x59\x48\x89\x01"); return INT; }
    if (t==K_ALLOC) { next(); arity(args(0,1),1,"alloc"); calls++; patch(jmp32("\xe8",1), rt_alloc); return INT; }
    if (t==K_SYS) { /* sys(nr, up to 6 args): any Linux system call */
        next(); int n = args(0,0); calls++; if (n<1||n>7) die("sys takes 1 to 7 arguments");
        /* pop into rax rdi rsi rdx r10 r8 r9 */
        static const char *pop[] = {"\x58","\x5f","\x5e","\x5a","\x41\x5a","\x41\x58","\x41\x59"};
        for (int i=n-1;i>=0;i--) emit(pop[i], strlen(pop[i]));
        E("\x0f\x05"); return INT;
    }
    if (t==T_ID) {
        const char *s = tk.s; int n = tk.n, at = errline; next();
        if (!isop("(")) {
            int v = find_var(s,n);
            if (v<0) { errline = at; die("unknown variable '%.*s'", n, s); }
            size_t from = len;
            if (sc->v[v].ty==FLOAT) { fload_to(0,v); lf.at = from; lf.end = len; lf.v = v; }
            else { load_to(0,v); lv.at = from; lv.end = len; lv.v = v; }
            return sc->v[v].ty;
        }
        int k = find_struct(s,n);
        if (k>=0) {                                           /* Name() or Name(every field) */
            int16_t want_ty[MAXFIELD]; Struct *S = &structs[k];
            for (int i=0;i<MAXARG;i++) want_ty[i] = i<S->n ? S->f[i].ty : INT;
            int c = args(want_ty,0); calls++;
            if (c && c!=S->n) die("'%.*s' takes 0 or %d values", n, s, S->n);
            movimm(8*(S->n?S->n:1)); patch(jmp32("\xe8",1), rt_alloc);
            for (int i=c-1;i>=0;i--) { E("\x59\x48\x89\x88"); e32(8*i); }   /* pop rcx; mov [rax+8i],rcx */
            return STRUCT+k;
        }
        int f = fn_slot(s,n), c = args(fns[f].pty,1); calls++;
        if (fns[f].arity<0) fns[f].arity = c;
        else if (fns[f].arity!=c) die("'%.*s' takes %d argument(s)", n, s, fns[f].arity);
        E("\xff\x14\x25"); e32(TAB_BASE + 8*f);               /* call [slot] */
        if (c>1) { E("\x48\x81\xc4"); e32(8*(c-1)); }         /* the last one was not pushed */
        return fns[f].rty;
    }
    die("expected a value");
}
static int primary(void) {
    if (eat("-")) {
        size_t at = len; int ty = primary();
        if (ty>=STRUCT) die("a struct is not a number");
        if (ty==FLOAT) E("\x48\xb8\0\0\0\0\0\0\0\x80\x66\x48\x0f\x6e\xc8\x66\x0f\x57\xc1");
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
            for (i=0;i<S->n;i++) if (S->f[i].n==tk.n && !memcmp(S->f[i].s,tk.s,tk.n)) break;
            if (i==S->n) die("'%.*s' has no field '%.*s'", S->nlen, S->name, tk.n, tk.s);
            ty = S->f[i].ty; next();
            lm.at = len; if (ty==FLOAT) E("\xf2\x0f\x10\x80"); else E("\x48\x8b\x80"); e32(8*i);
            lm.end = len; lm.elem = 0; lm.d = 8*i; lm.ty = ty;
        } else if (isop("[") && errline==prevline) {          /* a[i]: 8-byte integer element */
            coerce(ty,INT); next();
            Spill s = spill(INT); size_t mid = len; int_expr(); want("]"); to_rcx(s,mid);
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
static void block(void) {
    want("{"); sc->nest++;
    while (!eat("}")) {
        if (tk.t==T_EOF) { if (!force) die("missing '}'"); warn("repaired: added '}' at the end of the file"); break; }
        guarded(0);
    }
    sc->nest--;
}
static void rewrite_hook(const char *p, long n);

static void string_lit(void) {
    size_t over = jmp32("\xe9",1), at = len;
    for (int i=0;i<tk.n;i++) {
        char c = tk.s[i];
        if (c=='\\' && i+1<tk.n) { c = tk.s[++i]; c = c=='n' ? '\n' : c=='t' ? '\t' : c; }
        eb(c);
    }
    size_t n = len-at; patch(over,len);
    E("\x48\xbe"); e64(CODE_BASE+at); eb(0xba); e32(n);       /* rsi=ptr, edx=len */
    next();
}
static void charout(char c) {
    size_t over = jmp32("\xe9",1), at = len; eb(c); patch(over,len);
    E("\x48\xbe"); e64(CODE_BASE+at); E("\xba\x01\0\0\0");
    patch(jmp32("\xe8",1), rt_str);
}
static void statement(void) {
    int t = tk.t;
    if (t==K_PRINT) {
        next();
        for (int first=1;;first=0) {
            if (!first) charout(' ');
            if (tk.t==T_STR) { string_lit(); patch(jmp32("\xe8",1), rt_str); }
            else { int ty = expr(); patch(jmp32("\xe8",1), ty==FLOAT ? rt_flt : rt_int); }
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
        next(); if (sc->rty<0) die("ret outside a function");
        coerce(expr(), sc->rty);
        size_t j = jmp32("\xe9",1); uint32_t prev = sc->rets; memcpy(code+j,&prev,4); sc->rets = j;   /* chained, patched in finish() */
    } else if (t==K_REWRITE) {
        next();
        if (aot) die("rewrite needs the live compiler; use 'orbit run'");
        if (tk.t!=T_STR) die("rewrite needs a string of Orbit source");
        string_lit();                                         /* rsi=ptr, edx=len */
        E("\x48\x89\xf7\x89\xd6\x48\xb8"); e64((uint64_t)(uintptr_t)rewrite_hook);   /* rdi=ptr, esi=len */
        patch(jmp32("\xe8",1), rt_ccall);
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
static void structure(void) {
    next(); if (tk.t!=T_ID) die("expected a struct name");
    if (find_struct(tk.s,tk.n)>=0) die("struct '%.*s' already exists", tk.n, tk.s);
    if (nstruct==MAXSTRUCT) die("too many structs");
    int k = nstruct; Struct *S = &structs[k]; *S = (Struct){.name=strndup(tk.s,tk.n), .nlen=tk.n}; next();
    want("{"); nstruct++;                                     /* visible to its own fields */
    while (!eat("}")) {
        if (tk.t!=T_ID || S->n==MAXFIELD) { nstruct = k; die("bad field in struct"); }
        S->f[S->n].s = strndup(tk.s,tk.n); S->f[S->n].n = tk.n; next();
        S->f[S->n++].ty = eat(":") ? type_name() : INT;
        eat(",");
    }
    if (S->n>MAXARG) { nstruct = k; die("too many fields"); }
}
static void function(void) {
    next(); if (tk.t!=T_ID) die("expected function name");
    const char *name = tk.s; int nl = tk.n, n = 0, rty = INT; next();
    const char *p[MAXARG]; int pn[MAXARG]; int16_t pt[MAXARG] = {0};
    want("(");
    if (!eat(")")) {
        do {
            if (tk.t!=T_ID || n==MAXARG) die("bad parameter");
            for (int i=0;i<n;i++) if (pn[i]==tk.n && !memcmp(p[i],tk.s,tk.n)) die("parameter '%.*s' is repeated", tk.n, tk.s);
            p[n]=tk.s; pn[n]=tk.n; next();
            if (eat(":")) pt[n] = type_name();
            n++;
        } while (eat(","));
        want(")");
    }
    if (eat("->")) rty = type_name();
    int f = fn_slot(name,nl); Fn *F = &fns[f];
    if (F->arity>=0 && F->arity!=n) die("'%.*s' has a different argument count elsewhere", nl, name);
    if (F->arity>=0 && (F->rty!=rty || memcmp(F->pty,pt,sizeof pt)))
        die(F->defined ? "'%.*s' was defined with other types" : "'%.*s' uses types, so define it before calling it", nl, name);
    F->arity = n; F->rty = rty; memcpy(F->pty,pt,sizeof pt);
    Scope *outer = sc, *s = calloc(1,sizeof *s); sc = s; s->rty = rty; s->nest = -1;   /* block() makes it 0 */
    size_t entry = len, fr = prologue();
    for (int i=0;i<n;i++) new_var(p[i],pn[i],pt[i]);
    if (n) { if (pt[n-1]==FLOAT) fstore(n-1); else store(n-1); }     /* the last one arrives in rax or xmm0 */
    for (int i=0;i<n-1;i++) {                                 /* the others were pushed */
        int r = R(i), f = r>=0 && pt[i]==FLOAT;
        if (f) { E("\xf2\x44\x0f\x10"); eb(0x85|(r&7)<<3); }
        else op3(0x48|(r<0 ? 0 : (r>>3)<<2), 0x8b, 0x85|(r<0 ? 0 : (r&7)<<3));
        e32(16 + 8*(n-2-i));
        if (r<0) store(i);
    }
    block();
    E("\x31\xc0\x66\x0f\xef\xc0");                            /* fall off the end: 0 */
    finish(fr);
    F->defined = 1; tab[f] = CODE_BASE + entry;               /* live swap */
    free(s); sc = outer;
}
/* one statement or definition; with --force a broken one is reported and skipped */
static void guarded(int top) {
    jmp_buf here, *outer = recover; Scope *scope = sc;
    const char *s0 = src; Token t0 = tk; size_t len0 = len, rets0 = sc->rets;
    int line0 = line, err0 = errline, prev0 = prevline;
    int vars0 = sc->n, ni0 = sc->ni, nf0 = sc->nf, nest0 = sc->nest;
    recover = &here;
    if (!setjmp(here)) {
        if (tk.t==K_FN || tk.t==K_STRUCT) {
            if (!top) die("definitions go at the top level");
            if (tk.t==K_STRUCT) structure();
            else { size_t over = jmp32("\xe9",1); function(); patch(over,len); }
        } else statement();
        recover = outer; return;
    }
    recover = outer; sc = scope; sc->n = vars0; sc->ni = ni0; sc->nf = nf0; sc->nest = nest0; sc->rets = rets0;
    waiting[0] = waiting[1] = 0; rewind_to(len0);
    src = s0; tk = t0; line = line0; errline = err0; prevline = prev0;
    int depth = 0, quiet = problems;
    do {                                                      /* skip the line and any block it opens */
        if (isop("{")) depth++;
        if (isop("}")) { if (!depth && !top) break; if (depth) depth--; }
        next();
    } while (tk.t!=T_EOF && (errline==err0 || depth>0));
    problems = quiet;
    warn_code("skipped a broken statement", err0);
}

/* compile one unit of source; returns offset of its top-level code */
static size_t unit(const char *text) {
    const char *os = src; int ol = line; Scope *outer = sc;
    Scope *top = calloc(1,sizeof *top); top->rty = -1;
    src = text; line = 1; next();
    /* top-level statements are chained: each run jumps over function bodies */
    sc = top;
    size_t entry = len, fr = prologue();
    while (tk.t!=T_EOF) {
        guarded(1);
    }
    finish(fr);
    for (int i=2;i<nfn;i++) if (!fns[i].defined) {
        errline = fns[i].line; recover = NULL;
        if (!force) die("function '%.*s' is never defined", fns[i].nlen, fns[i].name);
        warn("repaired: '%.*s' is never defined, calls to it return 0", fns[i].nlen, fns[i].name);
        tab[i] = CODE_BASE + len; fns[i].defined = 1;
        warn_code("called a missing function", fns[i].line);
        E("\x31\xc0\x66\x0f\xef\xc0\xc3");
    }
    free(top); sc = outer; src = os; line = ol;
    return entry;
}
static void rewrite_hook(const char *p, long n) {
    char *t = strndup(p,n);
    size_t at = unit(t);
    ((void(*)(void))(CODE_BASE+at))();
    free(t);
}

/* ---------- ELF writer ---------- */
typedef struct { uint32_t type, flags; uint64_t off, vaddr, paddr, filesz, memsz, align; } Ph;
static void write_elf(const char *path, size_t start) {
    uint8_t h[0x1000] = {0x7f,'E','L','F',2,1,1};
    uint16_t two=2, mach=62, ehsz=64, phsz=56, phn=2; uint32_t one=1; uint64_t entry=CODE_BASE+start, phoff=64;
    memcpy(h+16,&two,2); memcpy(h+18,&mach,2); memcpy(h+20,&one,4); memcpy(h+24,&entry,8);
    memcpy(h+32,&phoff,8); memcpy(h+52,&ehsz,2); memcpy(h+54,&phsz,2); memcpy(h+56,&phn,2);
    size_t clen = (len+0xfff)&~0xfffUL, tlen = 8*nfn;
    Ph ph[2] = {
        {1,5,0x1000,CODE_BASE,CODE_BASE,len,len,0x1000},
        {1,6,0x1000+clen,TAB_BASE,TAB_BASE,tlen,tlen,0x1000},
    };
    memcpy(h+64,ph,sizeof ph);
    FILE *f = fopen(path,"wb"); if (!f) { perror(path); exit(1); }
    fwrite(h,1,sizeof h,f); fwrite(code,1,len,f);
    fseek(f,0x1000+clen,SEEK_SET); fwrite(tab,1,tlen,f);
    if (fclose(f)) { perror(path); exit(1); }
    chmod(path,0755);
}

static void *map(unsigned long at, size_t n, int prot) {
    void *p = mmap((void*)at, n, prot, MAP_PRIVATE|MAP_ANONYMOUS|MAP_NORESERVE|MAP_FIXED_NOREPLACE, -1, 0);
    if (p != (void*)at) { perror("orbit: mmap"); exit(1); }
    return p;
}
int main(int argc, char **argv) {
    const char *file = NULL, *out = NULL; int ok = argc>2;
    int run = ok && !strcmp(argv[1],"run"); aot = ok && !strcmp(argv[1],"build");
    for (int i=2;i<argc;i++) {
        if (!strcmp(argv[i],"--force")) force = 1;
        else if (!strcmp(argv[i],"-o") && i+1<argc) out = argv[++i];
        else if (!file) file = argv[i];
        else ok = 0;
    }
    if (!ok || !file || (!run && !aot) || (aot && !out) || (run && out)) {
        fprintf(stderr,"usage: orbit run [--force] FILE | orbit build [--force] FILE -o OUT\n"); return 2;
    }
    structs = calloc(MAXSTRUCT, sizeof *structs);
    FILE *f = fopen(file,"rb"); if (!f) { perror(file); return 1; }
    fseek(f,0,SEEK_END); long n = ftell(f); rewind(f);
    char *text = calloc(1,n+1); if (fread(text,1,n,f)!=(size_t)n) { perror(file); return 1; } fclose(f);
    code = map(CODE_BASE, CODE_CAP, PROT_READ|PROT_WRITE|PROT_EXEC);
    tab  = map(TAB_BASE, MAXFN*8UL, PROT_READ|PROT_WRITE);
    runtime();
    size_t at = unit(text);
    if (problems) fprintf(stderr,"orbit: %d problem(s) reported above; the rest was compiled\n", problems);
    if (run) { ((void(*)(void))(CODE_BASE+at))(); return 0; }
    size_t start = len;                                       /* _start: call main; exit(0) */
    patch(jmp32("\xe8",1), at);
    E("\x31\xff\xb8\x3c\0\0\0\x0f\x05");
    write_elf(out, start);
    return 0;
}
