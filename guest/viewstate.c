#ifdef GERARD_HOST_TEST
#include <stdlib.h>
#include <string.h>
#else
#include <u.h>
#include <libc.h>
#endif
#include "viewstate.h"
void
viewinit(ViewState *v)
{
 memset(v,0,sizeof *v);v->sequence=-1;strcpy(v->state,"Idle");
}
int
viewupdate(ViewState *v, const char *text)
{
 unsigned long seq;
 const char *p;
 char word[16];
 int n;
 seq=0;p=text;
 if(*p<'0' || *p>'9') return -1;
 while(*p>='0' && *p<='9'){
  seq=seq*10+*p++-'0';
  if(seq>2147483647UL) return -1;
 }
 if(*p++!=' ') return -1;
 for(n=0;p[n] && p[n]!='\n' && n<15;n++) word[n]=p[n];
 word[n]=0;
 /* Require a complete record: partial truncate/write reads are ignored. */
 if(p[n]!='\n' || p[n+1]) return -1;
 if(strcmp(word,"Idle") && strcmp(word,"Working") && strcmp(word,"Done") && strcmp(word,"Error")) return -1;
 if((int)seq<v->sequence) return -1;
 if((int)seq==v->sequence){
  if(!strcmp(word,v->state)) return 0;
  if(!strcmp(word,"Working") && strcmp(v->state,"Idle")) return -1;
 }
 v->sequence=seq;v->phase=0;v->pending=!strcmp(word,"Working");strcpy(v->state,word);
 return 1;
}
const char*
viewtick(ViewState *v)
{
 static const char *labels[]={"Working.","Working..","Working..."};
 const char *s;
 if(!v->pending) return 0;
 s=labels[v->phase];v->phase=(v->phase+1)%3;return s;
}
void
viewabandon(ViewState *v)
{
 v->pending=0;
}
