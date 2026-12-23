/* Orbit: source -> x86-64 machine code, no LLVM, no external assembler.
   orbit run file.orb            compile in memory and execute
   orbit build file.orb -o out   write a standalone Linux ELF (no libc) */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <stdarg.h>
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

typedef struct { const char *name; int nlen, arity, defined, line; } Fn;
static Fn fns[MAXFN]; static int nfn;
static int hmap[MAXFN*2];

static const char *src; static int line = 1, errline = 1;
static void die(const char *fmt, ...) {
    va_list ap; va_start(ap, fmt);
    fprintf(stderr, "orbit: line %d: ", errline); vfprintf(stderr, fmt, ap); fputc('\n', stderr);
    exit(1);
}

/* ---------- lexer ---------- */
enum { T_EOF, T_NUM, T_STR, T_ID, T_OP,
       K_FN, K_IF, K_ELSE, K_WHILE, K_RET, K_PRINT, K_REWRITE,
       K_SYS, K_ALLOC, K_PEEK8, K_POKE8, K_PEEK, K_POKE };
static const struct { const char *sym, *word; int tok; } kw[] = {
    {"函","fn",K_FN}, {"若","if",K_IF}, {"否","else",K_ELSE}, {"当","while",K_WHILE},
    {"返","ret",K_RET}, {"印","pt",K_PRINT}, {"改","rewrite",K_REWRITE},
    {"系","sys",K_SYS}, {"内","alloc",K_ALLOC}, {"取","peek8",K_PEEK8},
    {"存","poke8",K_POKE8}, {"读","peek",K_PEEK}, {"写","poke",K_POKE},
};
static struct { int t; int64_t num; const char *s; int n; } tk;

static int isid(char c) { return c=='_' || (c>='a'&&c<='z') || (c>='A'&&c<='Z') || (c>='0'&&c<='9'); }
static void next(void) {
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
        char *e; tk.num = (int64_t)strtoull(src, &e, 0); src = e; tk.t = T_NUM;
    } else if (*src=='"') {
        const char *p = ++src;
        while (*p && *p!='"') p += (*p=='\\' && p[1]) ? 2 : 1;
        if (!*p) die("unterminated string");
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
        die("unknown symbol");
    } else {
        static const char *two[] = {"==","!=","<=",">=","&&","||","<<",">>"};
        tk.t = T_OP;
        for (int i=0;i<8;i++) if (src[0]==two[i][0]&&src[1]==two[i][1]) { src+=2; tk.n=2; return; }
        src++;
    }
    tk.n = src-tk.s;
}
static int isop(const char *o) { return tk.t==T_OP && (int)strlen(o)==tk.n && !memcmp(o,tk.s,tk.n); }
static int eat(const char *o) { if (isop(o)) { next(); return 1; } return 0; }
static void want(const char *o) { if (!eat(o)) die("expected '%s'", o); }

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
static size_t rt_int, rt_str;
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
}

/* ---------- symbols ---------- */
static int fn_slot(const char *s, int n) {
    uint32_t h = 2166136261u; for (int i=0;i<n;i++) h = (h^(uint8_t)s[i])*16777619u;
    for (uint32_t i = h % (MAXFN*2);; i = (i+1) % (MAXFN*2)) {
        if (!hmap[i]) {
            if (nfn >= MAXFN) die("too many functions");
            char *c = malloc(n); memcpy(c,s,n);
            fns[nfn] = (Fn){c,n,-1,0,line}; hmap[i] = ++nfn; return nfn-1;
        }
        Fn *f = &fns[hmap[i]-1];
        if (f->nlen==n && !memcmp(f->name,s,n)) return hmap[i]-1;
    }
}
typedef struct { struct { const char *s; int n; } v[MAXVAR]; int n; } Scope;
static Scope *sc;
static int var(const char *s, int n, int create) {
    for (int i=0;i<sc->n;i++) if (sc->v[i].n==n && !memcmp(sc->v[i].s,s,n)) return i;
    if (!create) die("unknown variable '%.*s'", n, s);
    if (sc->n==MAXVAR) die("too many variables");
    sc->v[sc->n].s=s; sc->v[sc->n].n=n; return sc->n++;
}
static int off(int slot) { return slot >= 0 ? -8*(slot+1) : 0; }
static void load(int d)  { E("\x48\x8b\x85"); e32(d); }
static void store(int d) { E("\x48\x89\x85"); e32(d); }

/* ---------- expressions: result in rax ---------- */
static void expr(void);
static int args(void) {
    int n = 0; want("(");
    if (!eat(")")) { do { expr(); eb(0x50); n++; if (n>MAXARG) die("too many arguments"); } while (eat(",")); want(")"); }
    return n;
}
static void arity(int n, int need, const char *what) { if (n!=need) die("%s takes %d argument(s)", what, need); }
static void primary(void) {
    int t = tk.t;
    if (t==T_NUM) { movimm(tk.num); next(); return; }
    if (eat("(")) { expr(); want(")"); return; }
    if (eat("-")) { primary(); E("\x48\xf7\xd8"); return; }
    if (eat("!")) { primary(); E("\x48\x85\xc0\x0f\x94\xc0\x0f\xb6\xc0"); return; }
    if (t==K_PEEK8) { next(); arity(args(),1,"peek8"); E("\x58\x48\x0f\xb6\x00"); return; }
    if (t==K_PEEK)  { next(); arity(args(),1,"peek");  E("\x58\x48\x8b\x00"); return; }
    if (t==K_POKE8) { next(); arity(args(),2,"poke8"); E("\x59\x58\x88\x08\x48\x89\xc8"); return; }
    if (t==K_POKE)  { next(); arity(args(),2,"poke");  E("\x59\x58\x48\x89\x08\x48\x89\xc8"); return; }
    if (t==K_ALLOC) { /* mmap(0,n,RW,PRIVATE|ANON,-1,0) */
        next(); arity(args(),1,"alloc");
        E("\x5e\x31\xff\xba\x03\0\0\0\x41\xba\x22\0\0\0\x49\xc7\xc0\xff\xff\xff\xff\x45\x31\xc9\xb8\x09\0\0\0\x0f\x05");
        return;
    }
    if (t==K_SYS) { /* sys(nr, up to 6 args): any Linux system call */
        next(); int n = args(); if (n<1||n>7) die("sys takes 1 to 7 arguments");
        /* pop into rax rdi rsi rdx r10 r8 r9 */
        static const char *pop[] = {"\x58","\x5f","\x5e","\x5a","\x41\x5a","\x41\x58","\x41\x59"};
        for (int i=n-1;i>=0;i--) emit(pop[i], strlen(pop[i]));
        E("\x0f\x05"); return;
    }
    if (t==T_ID) {
        const char *s = tk.s; int n = tk.n, at = errline; next();
        if (isop("(")) {
            int f = fn_slot(s,n), c = args();
            if (fns[f].arity<0) fns[f].arity = c;
            else if (fns[f].arity!=c) die("'%.*s' takes %d argument(s)", n, s, fns[f].arity);
            E("\xff\x14\x25"); e32(TAB_BASE + 8*f);           /* call [slot] */
            if (c) { E("\x48\x81\xc4"); e32(8*c); }
        } else { int after = errline; errline = at; load(off(var(s,n,0))); errline = after; }
        return;
    }
    die("expected a value");
}
static const struct { const char *op; int prec; const char *code; int n; } bin[] = {
#define B(o,p,c) {o,p,c,sizeof(c)-1}
#define CMP(cc) "\x48\x39\xc8\x0f" cc "\xc0\x0f\xb6\xc0"
    B("||",1,""), B("&&",2,""),
    B("|",3,"\x48\x09\xc8"), B("^",4,"\x48\x31\xc8"), B("&",5,"\x48\x21\xc8"),
    B("==",6,CMP("\x94")), B("!=",6,CMP("\x95")),
    B("<",7,CMP("\x9c")), B("<=",7,CMP("\x9e")), B(">",7,CMP("\x9f")), B(">=",7,CMP("\x9d")),
    B("<<",8,"\x48\xd3\xe0"), B(">>",8,"\x48\xd3\xf8"),
    B("+",9,"\x48\x01\xc8"), B("-",9,"\x48\x29\xc8"),
    B("*",10,"\x48\x0f\xaf\xc1"), B("/",10,"\x48\x99\x48\xf7\xf9"), B("%",10,"\x48\x99\x48\xf7\xf9\x48\x89\xd0"),
};
static void climb(int min) {
    primary();
    for (;;) {
        int i, N = sizeof bin/sizeof *bin;
        for (i=0;i<N;i++) if (isop(bin[i].op)) break;
        if (i==N || bin[i].prec<min) return;
        next();
        if (bin[i].prec<=2) {                                 /* short circuit */
            E("\x48\x85\xc0\x0f\x95\xc0\x0f\xb6\xc0\x48\x85\xc0");
            size_t j = jmp32(bin[i].prec==1 ? "\x0f\x85" : "\x0f\x84", 2);
            climb(bin[i].prec+1);
            E("\x48\x85\xc0\x0f\x95\xc0\x0f\xb6\xc0");
            patch(j,len);
        } else {
            eb(0x50); climb(bin[i].prec+1);
            E("\x48\x89\xc1\x58");                            /* mov rcx,rax; pop rax */
            emit(bin[i].code, bin[i].n);
        }
    }
}
static void expr(void) { climb(1); }

/* ---------- statements ---------- */
static void statement(void);
static void block(void) { want("{"); while (!eat("}")) { if (tk.t==T_EOF) die("missing '}'"); statement(); } }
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
            else { expr(); patch(jmp32("\xe8",1), rt_int); }
            if (!eat(",")) break;
        }
        charout('\n');
    } else if (t==K_IF) {
        next(); expr(); E("\x48\x85\xc0");
        size_t no = jmp32("\x0f\x84",2); block();
        if (tk.t==K_ELSE) {
            next(); size_t end = jmp32("\xe9",1); patch(no,len);
            if (tk.t==K_IF) statement(); else block();
            patch(end,len);
        } else patch(no,len);
    } else if (t==K_WHILE) {
        next(); size_t top = len; expr(); E("\x48\x85\xc0");
        size_t out = jmp32("\x0f\x84",2); block();
        patch(jmp32("\xe9",1), top); patch(out,len);
    } else if (t==K_RET) {
        next(); expr(); E("\xc9\xc3");
    } else if (t==K_REWRITE) {
        next();
        if (aot) die("rewrite needs the live compiler; use 'orbit run'");
        if (tk.t!=T_STR) die("rewrite needs a string of Orbit source");
        string_lit();                                         /* rsi=ptr, edx=len */
        E("\x48\x89\xf7\x89\xd6\x48\x89\xe3\x48\x83\xe4\xf0\x48\xb8");
        e64((uint64_t)(uintptr_t)rewrite_hook);
        E("\xff\xd0\x48\x89\xdc");
    } else if (t==T_ID) {
        const char *save = src, *s = tk.s; int n = tk.n, sl = line; next();
        if (eat("=")) { expr(); store(off(var(s,n,1))); }
        else { src = save; line = sl; tk.t=T_ID; tk.s=s; tk.n=n; expr(); }
    } else expr();
}

/* ---------- functions and units ---------- */
static size_t prologue(void) { E("\x55\x48\x89\xe5\x48\x81\xec"); size_t at = len; e32(0); return at; }
static void frame(size_t at) { uint32_t n = (sc->n*8 + 15) & ~15; memcpy(code+at,&n,4); }

static void function(void) {
    next(); if (tk.t!=T_ID) die("expected function name");
    int f = fn_slot(tk.s,tk.n); next();
    Scope *outer = sc, *s = calloc(1,sizeof *s); sc = s;
    const char *p[MAXARG]; int pn[MAXARG], n = 0;
    want("(");
    if (!eat(")")) { do { if (tk.t!=T_ID || n==MAXARG) die("bad parameter"); p[n]=tk.s; pn[n++]=tk.n; next(); } while (eat(",")); want(")"); }
    if (fns[f].arity>=0 && fns[f].arity!=n) die("'%.*s' has a different argument count elsewhere", fns[f].nlen, fns[f].name);
    fns[f].arity = n; fns[f].defined = 1;
    size_t entry = len, fr = prologue();
    for (int i=0;i<n;i++) { load(16 + 8*(n-1-i)); store(off(var(p[i],pn[i],1))); }
    block();
    E("\x31\xc0\xc9\xc3");
    frame(fr);
    tab[f] = CODE_BASE + entry;                               /* live swap */
    free(s); sc = outer;
}

/* compile one unit of source; returns offset of its top-level code */
static size_t unit(const char *text) {
    const char *os = src; int ol = line; Scope *outer = sc;
    Scope *top = calloc(1,sizeof *top);
    src = text; line = 1; next();
    /* top-level statements are chained: each run jumps over function bodies */
    sc = top;
    size_t entry = len; eb(0x53); size_t fr = prologue();     /* push rbx */
    while (tk.t!=T_EOF) {
        if (tk.t==K_FN) { size_t over = jmp32("\xe9",1); function(); patch(over,len); }
        else statement();
    }
    E("\x31\xc0\xc9\x5b\xc3");
    frame(fr);
    for (int i=0;i<nfn;i++) if (!fns[i].defined) { errline = fns[i].line; die("function '%.*s' is never defined", fns[i].nlen, fns[i].name); }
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
    size_t clen = (len+0xfff)&~0xfffUL, tlen = 8*(nfn?nfn:1);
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
    int run = argc==3 && !strcmp(argv[1],"run");
    aot = argc==5 && !strcmp(argv[1],"build") && !strcmp(argv[3],"-o");
    if (!run && !aot) { fprintf(stderr,"usage: orbit run FILE | orbit build FILE -o OUT\n"); return 2; }
    FILE *f = fopen(argv[2],"rb"); if (!f) { perror(argv[2]); return 1; }
    fseek(f,0,SEEK_END); long n = ftell(f); rewind(f);
    char *text = calloc(1,n+1); if (fread(text,1,n,f)!=(size_t)n) { perror(argv[2]); return 1; } fclose(f);
    code = map(CODE_BASE, CODE_CAP, PROT_READ|PROT_WRITE|PROT_EXEC);
    tab  = map(TAB_BASE, MAXFN*8UL, PROT_READ|PROT_WRITE);
    runtime();
    size_t at = unit(text);
    if (run) { ((void(*)(void))(CODE_BASE+at))(); return 0; }
    size_t start = len;                                       /* _start: call main; exit(0) */
    patch(jmp32("\xe8",1), at);
    E("\x31\xff\xb8\x3c\0\0\0\x0f\x05");
    write_elf(argv[4], start);
    return 0;
}
