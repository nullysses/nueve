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

int
viewinsert(char *text, int capacity, int *cursor, const char *bytes)
{
 int size,n;
 size=strlen(text);n=strlen(bytes);
 if(*cursor<0 || *cursor>size || size+n>=capacity)return -1;
 memmove(text+*cursor+n,text+*cursor,size-*cursor+1);
 memcpy(text+*cursor,bytes,n);*cursor+=n;return 0;
}
void
viewedit(char *text, int *cursor, int operation)
{
 int start,end,n;
 n=strlen(text);start=end=*cursor;
 if(start<0 || start>n)return;
 if(operation<0 && start>0){
  start--;while(start>0 && ((unsigned char)text[start]&0xc0)==0x80)start--;
 }
 if(operation>0 && end<n){
  end++;while(end<n && ((unsigned char)text[end]&0xc0)==0x80)end++;
 }
 if(operation==-2){*cursor=start;return;}
 if(operation==2){*cursor=end;return;}
 memmove(text+start,text+end,n-end+1);*cursor=start;
}

/* Accept only complete trusted startup records; partial reads grant no choice. */
int
viewchoice(const char *text, char *policy, int *enabled)
{
 const char *space,*value;int length,on;
 space=strchr(text,' ');if(!space)return -1;
 length=space-text;if(length<1 || length>31)return -1;
 value=space+1;
 if(!strcmp(value,"on\n"))on=1;
 else if(!strcmp(value,"off\n"))on=0;
 else if(!strcmp(value,"inherited\n") || !strcmp(value,"mapped\n"))on=1;
 else return -1;
 memcpy(policy,text,length);policy[length]=0;
 if(strcmp(policy,"optional") && strcmp(policy,"disabled") && strcmp(policy,"inherited") && strcmp(policy,"configured") && strcmp(policy,"unavailable"))return -1;
 if(!strcmp(policy,"optional") && strcmp(value,"on\n") && strcmp(value,"off\n"))return -1;
 *enabled=on;return 0;
}
