#ifdef GERARD_HOST_TEST
#include <stdlib.h>
#include <string.h>
#else
#include <u.h>
#include <libc.h>
#endif
#include "markdown.h"

static void
putspan(MdLine *l, int *n, const char *s, int len, int style)
{
 int i;
 for(i=0; i<len; i++){
  l->text[*n] = s[i];
  l->style[(*n)++] = style;
 }
}

/* Delimiters without a matching closer are displayed literally. No HTML parsing. */
static void
inlinefmt(MdLine *l, const char *s, int prefix)
{
 int i, n, k, bits, width;
 const char *end, *label, *url, *close;
 char mark[4];
 n = 0;
 putspan(l,&n,s,prefix,0);
 for(i=prefix; s[i];){
  if(s[i]=='\\' && s[i+1] && strchr("\\`*_{}[]()#+-.!>", s[i+1])){
   putspan(l, &n, s+i+1, 1, 0); i+=2; continue;
  }
  if(s[i]=='[' && (label=strchr(s+i+1, ']')) != 0 && label[1]=='('){
   url=label+2; close=url;
   /* Balanced URL parentheses; spaces/quotes are left literal as unsupported. */
   k=1;
   while(*close && k){
    if(*close=='(') k++;
    if(*close==')') k--;
    if(k) close++;
   }
   if(k==0){
    putspan(l, &n, s+i+1, label-s-i-1, MdLink);
    putspan(l, &n, " <", 2, MdLink);
    putspan(l, &n, url, close-url, MdLink);
    putspan(l, &n, ">", 1, MdLink);
    i=close-s+1; continue;
   }
  }
  if(s[i]=='`' || s[i]=='*' || s[i]=='_'){
   width=1;
   while(s[i+width]==s[i] && width<3) width++;
   if(s[i]=='`') bits=MdMono;
   else bits=width==1 ? MdItalic : (width==2 ? MdBold : MdBold|MdItalic);
   memset(mark, s[i], width); mark[width]=0;
   end=strstr(s+i+width, mark);
   /* Word-internal underscores are ordinary text. */
   if(end && end>s+i+width && !(s[i]=='_' && i && s[i-1]!=' ' && s[i-1]!='(')){
    putspan(l, &n, s+i+width, end-s-i-width, bits);
    i=end-s+width; continue;
   }
  }
  putspan(l, &n, s+i, 1, 0); i++;
 }
 l->text[n]=0;
}

/* Trailing Markdown hard-break spaces and double sentence spaces are prose.
 * Internal column gaps, tabs and drawing punctuation remain preformatted. */
static int
aligned(const char *s)
{
 int i,n;
 n=strlen(s);
 while(n>0 && (s[n-1]==' ' || s[n-1]=='\r'))n--;
 for(i=0;i+2<n;i++)if(s[i]==' ' && s[i+1]==' ' && s[i+2]==' ')return 1;
 return 0;
}

/* Two-space columns in adjacent ASCII rows are stronger evidence of a
 * diagram/table than ordinary double sentence spaces in one prose line. */
static int
samecolumns(const char *a, const char *b)
{
 int i,n,m;
 n=strlen(a);m=strlen(b);if(m<n)n=m;
 for(i=1;i+2<n;i++){
  if(a[i]==' ' && a[i+1]==' ' && b[i]==' ' && b[i+1]==' '
  && a[i-1]!=' ' && b[i-1]!=' ' && a[i+2]!=' ' && b[i+2]!=' ')return 1;
 }
 return 0;
}

void
mdfree(MdDoc *doc)
{
 int i;
 for(i=0; i<doc->count; i++){
  free(doc->lines[i].text); free(doc->lines[i].style);
 }
 free(doc->lines); doc->lines=0; doc->count=0;
}

int
mdparse(const char *raw, MdDoc *doc, int literal)
{
 const char *p, *end, *body;
 char *line, fence;
 int n, cap, nfence, indent, run, kind, i, heading, notice, attribution, prefix, pre, runfence, rcid;
 MdLine *l;
 memset(doc, 0, sizeof *doc);
 cap=1;
 for(p=raw; *p; p++) if(*p=='\n') cap++;
 doc->lines=calloc(cap, sizeof(MdLine));
 if(doc->lines==0) return -1;
 fence=0; nfence=0; notice=0; attribution=0; runfence=0;rcid=0;
 /* Only known host envelope forms are visually separated; not execution proof. */
 if(!literal && (!strncmp(raw,"[Nueve ",7) || !strncmp(raw,"Namespace runtime",17) || !strncmp(raw,"[Namespace runtime",18))
 && strstr(raw,"\n\nAssistant:\n")) notice=1;
 p=raw;
 do{
  end=strchr(p,'\n'); n=end ? (int)(end-p) : (int)strlen(p);
  line=malloc(n+1);
  if(line==0){mdfree(doc); return -1;}
  memcpy(line,p,n); line[n]=0;
  body=line; kind=MdText;prefix=0;
  if(notice && !strcmp(line,"Assistant:") && p>raw && p[-1]=='\n') notice=0;
  if(!literal && !strncmp(line,"Web source attribution (host record;",35)) attribution=1;
  if(literal) kind=MdPre;
  else if(notice || attribution || !strncmp(line,"Web attribution warning:",24)) kind=MdNotice;
  else if(fence){
   run=0; while(line[run]==fence) run++;
   i=run; while(line[i]==' ' || line[i]=='\t' || line[i]=='\r') i++;
   if(run>=nfence && !line[i]){fence=0;runfence=0; free(line); goto next;}
   kind=MdCode;
  }else{
   indent=0; while(line[indent]==' ' && indent<4) indent++;
   run=0; while(line[indent+run] && line[indent+run]==line[indent] && (line[indent]=='`' || line[indent]=='~')) run++;
   if(indent<=3 && run>=3){
    fence=line[indent];nfence=run;
    /* Only explicitly labeled rc blocks receive a human-run control. */
    runfence=fence=='`' && !strncmp(line+indent+run,"rc",2) &&
             (line[indent+run+2]==' ' || line[indent+run+2]=='\t' || line[indent+run+2]=='\r' || line[indent+run+2]==0);
    if(runfence)rcid++;
    free(line);goto next;
   }
   if(indent>=4 || line[0]=='\t') kind=MdPre;
   else{
    heading=0; while(line[heading]=='#' && heading<6) heading++;
    if(heading && line[heading]==' '){kind=MdHeading;body=line+heading+1;}
    else if((line[indent]=='-' || line[indent]=='*' || line[indent]=='+') && line[indent+1]==' '){kind=MdList;prefix=indent+2;}
    else{
     i=indent; while(line[i]>='0' && line[i]<='9') i++;
     if(i>indent && (line[i]=='.' || line[i]==')') && line[i+1]==' '){kind=MdList;prefix=i+2;}
     /* Conservatively preserve spacing in un-fenced ASCII art. */
     else if(aligned(line) || strchr(line,'\t') || strchr(line,'|') || strstr(line," -> ") || strstr(line," <- ") ||
             (line[0] && strspn(line," /\\|_-=+*.^()[]<>~#:")==strlen(line))) kind=MdPre;
    }
   }
  }
  l=&doc->lines[doc->count++]; l->kind=kind; l->runnable=kind==MdCode && runfence; l->runid=l->runnable?rcid:0;
  /* Link display adds at most three bytes per Markdown link. */
  l->text=malloc(n*2+8); l->style=calloc(n*2+8,1);
  if(!l->text || !l->style){free(line);mdfree(doc);return -1;}
  if(kind==MdCode || kind==MdPre || kind==MdNotice) strcpy(l->text,body);
  else inlinefmt(l,body,prefix);
  free(line);
 next:
  if(!end) break;
  p=end+1;
 }while(*p);
 /* Extend real preformatting evidence across adjacent diagram lines, not
  * across every multiline paragraph. Hard lines and original bytes stay intact. */
 for(i=0; i<doc->count;){
  run=i;pre=0;
  while(run<doc->count && doc->lines[run].text[0] &&
        strspn(doc->lines[run].text," \t\r")!=strlen(doc->lines[run].text) &&
        (doc->lines[run].kind==MdText || doc->lines[run].kind==MdPre)){
   if(doc->lines[run].kind==MdPre)pre=1;
   run++;
  }
  if(!pre){
   for(heading=i+1;heading<run;heading++)
    if(samecolumns(doc->lines[heading-1].text,doc->lines[heading].text)){pre=1;break;}
  }
  if(pre && run-i>1){
   for(heading=i; heading<run; heading++) doc->lines[heading].kind=MdPre;
  }
  i=run>i ? run : i+1;
 }
 return 0;
}

/* Append independent display sections; do not let fences/styles cross turns. */
int
mdappend(MdDoc *dest, const char *text, int literal, int kind)
{
 MdDoc part;MdLine *lines;int i;
 memset(&part,0,sizeof part);
 if(mdparse(text,&part,literal)<0)return -1;
 lines=realloc(dest->lines,(dest->count+part.count)*sizeof(MdLine));
 if(lines==0 && dest->count+part.count){mdfree(&part);return -1;}
 dest->lines=lines;
 for(i=0;i<part.count;i++){
  if(kind>=0)part.lines[i].kind=kind;
  dest->lines[dest->count+i]=part.lines[i];
 }
 dest->count+=part.count;free(part.lines);return 0;
}
