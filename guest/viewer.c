/* Native chat: event-driven composer and local scrollback; inference stays in parent. */
#include <u.h>
#include <libc.h>
#include <draw.h>
#include <event.h>
#include <keyboard.h>
#include "markdown.h"
#include "viewstate.h"

enum { Maxresponse=262144 };
static char *directory, *mountroot, *conversation, *raw;
static int rawbytes, parentpid;
static MdDoc doc;
static Image *ink, *blue, *muted, *shade, *noticebg;
static Font *fixed;
static int top, horizontal, literal, loaded, total, lh, previousbuttons;
static ViewState view;
static char working[16];
static vlong started;
static char feedback[160];
static void toggleraw(void);
static void settingspaint(void);
static int settingsactive;
static void
settingsnote(void*, char *message)
{
 if(!strcmp(message,"alarm")){werrstr("settings I/O timed out");noted(NCONT);}
 noted(NDFLT);
}
static Rectangle body, header, composer;
static char draft[16385];
static int cursor, inputfd, sending, expected, questioned=-1, historybytes;

typedef struct Row Row;
struct Row { int line, begin, end; };
static Row *rows;
static int nrows;

static int
cell(char *s, Rune *r)
{
 int n;
 n=chartorune(r,s);
 return n>0 ? n : 1;
}

static void
layout(void)
{
 int i, j, begin, x, width, n, step, cap;
 Rune r;
 MdLine *l;
 cap=2;for(i=0;i<doc.count;i++)cap+=strlen(doc.lines[i].text)+1;
 free(rows); rows=malloc(cap*sizeof(Row)); nrows=0;
 if(rows==nil) sysfatal("Gerard rows: out of memory");
 width=Dx(body)-20;
 if(width<40) width=40;
 for(i=0;i<doc.count;i++){
  l=&doc.lines[i]; begin=0; x=0;
  for(j=0;l->text[j];j+=n){
   n=cell(l->text+j,&r);
   step=r=='\t' ? (8-(x/stringwidth(fixed," "))%8)*stringwidth(fixed," ") : runestringnwidth(fixed,&r,1);
   if(l->kind!=MdCode && l->kind!=MdPre && x+step>width && j>begin){
    rows[nrows].line=i; rows[nrows].begin=begin; rows[nrows++].end=j; begin=j; x=0;
   }
   x+=step;
  }
  rows[nrows].line=i; rows[nrows].begin=begin; rows[nrows++].end=j;
 }
 total=nrows;
 if(top>=total) top=total>0 ? total-1 : 0;
}

static void
paintstatus(void)
{
 char buf[256];long elapsed;
 draw(screen,header,shade,nil,ZP);
 if(view.pending){
  elapsed=(nsec()-started)/1000000000;
  snprint(buf,sizeof buf,"%s  %ldm%02lds  Ctrl-C: abandon",working,elapsed/60,elapsed%60);
 }
 else if(feedback[0]) snprint(buf,sizeof buf,"%s",feedback);
 else snprint(buf,sizeof buf,"%s   %s   %d/%d", view.state, literal?"Raw":"Markdown", top+1,total);
 string(screen,addpt(header.min,Pt(8,3)),ink,ZP,fixed,buf);
 string(screen,addpt(header.min,Pt(8,lh+3)),muted,ZP,fixed,"Gerard chat — Enter: send   button 2: actions");
 flushimage(display,1);
}

static void
paint(void)
{
 int i,j,n,x,y,k,step;
 Rune r;
 Row *row;
 MdLine *l;
 Image *color;
 Rectangle clip;
 char buf[UTFmax+1];
 draw(screen,screen->r,display->white,nil,ZP);
 header=Rect(screen->r.min.x,screen->r.min.y,screen->r.max.x,screen->r.min.y+2*lh+6);
 composer=Rect(screen->r.min.x+8,screen->r.max.y-4*lh-12,screen->r.max.x-8,screen->r.max.y-5);
 if(composer.min.y<header.max.y+2*lh)composer.min.y=header.max.y+2*lh;
 body=Rect(screen->r.min.x+8,header.max.y+5,screen->r.max.x-8,composer.min.y-6);
 if(Dy(body)<lh) body.max.y=body.min.y+lh;
 layout();
 clip=screen->clipr; replclipr(screen,0,body);
 y=body.min.y;
 for(i=top;i<nrows && y+lh<=body.max.y;i++,y+=lh){
  row=&rows[i]; l=&doc.lines[row->line];
  if(l->kind==MdCode || l->kind==MdPre || l->kind==MdNotice)
   draw(screen,Rect(body.min.x,y,body.max.x,y+lh),l->kind==MdNotice?noticebg:shade,nil,ZP);
  x=body.min.x;
  if(l->kind==MdCode || l->kind==MdPre) x-=horizontal*stringwidth(fixed," ");
  k=0;
  for(j=row->begin;j<row->end;j+=n){
   n=cell(l->text+j,&r);
   if(r=='\t'){
    step=8-k%8; x+=step*stringwidth(fixed," "); k+=step; continue;
   }
   memcpy(buf,l->text+j,n);buf[n]=0;
   step=stringwidth(fixed,buf); k++;
   color=l->kind==MdNotice ? muted : (l->kind==MdHeading || (l->style[j]&(MdLink|MdItalic)))?blue:ink;
   if(l->style[j]&MdMono) draw(screen,Rect(x,y,x+step,y+lh),shade,nil,ZP);
   if(x+step>=body.min.x && x<body.max.x){
    string(screen,Pt(x,y),color,ZP,fixed,buf);
    if(l->kind==MdHeading || (l->style[j]&MdBold)) string(screen,Pt(x+1,y),color,ZP,fixed,buf);
    if(l->style[j]&MdItalic) line(screen,Pt(x,y+lh-2),Pt(x+step,y+lh-2),Endsquare,Endsquare,0,color,ZP);
   }
   x+=step;
  }
 }
 replclipr(screen,0,clip);
 draw(screen,composer,shade,nil,ZP);
 string(screen,addpt(composer.min,Pt(3,1)),muted,ZP,fixed,(sending||view.pending)?"Draft next question (waiting)":"Question / command:");
 {
  int i,n,x,y,cx,cy,lineindex,cursorline,first,columns,col,step;
  Rune r;char bytes[UTFmax+1];
  columns=Dx(composer)-12;if(columns<1)columns=1;
  cursorline=col=0;
  for(i=0;i<cursor;i+=n){
   n=cell(draft+i,&r);if(r=='\n'){cursorline++;col=0;}
   else{step=r=='\t'?4*stringwidth(fixed," "):runestringnwidth(fixed,&r,1);
    if(col+step>columns && col){cursorline++;col=0;}col+=step;
    if(col>=columns){cursorline++;col=0;}}
  }
  first=cursorline>1?cursorline-1:0;lineindex=col=0;cx=cy=-1;
  for(i=0;;i+=n){
   x=composer.min.x+4+col;y=composer.min.y+lh+3+(lineindex-first)*lh;
   if(i==cursor){cx=x;cy=y;}
   if(!draft[i])break;
   n=cell(draft+i,&r);
   step=r=='\t'?4*stringwidth(fixed," "):runestringnwidth(fixed,&r,1);
   if(r!='\n' && col+step>columns && col){lineindex++;col=0;x=composer.min.x+4;y+=lh;if(i==cursor){cx=x;cy=y;}}
   if(r!='\n' && r!='\t' && lineindex>=first && lineindex<first+2){memcpy(bytes,draft+i,n);bytes[n]=0;string(screen,Pt(x,y),ink,ZP,fixed,bytes);}
   if(r=='\n'){lineindex++;col=0;}else{col+=step;if(col>=columns){lineindex++;col=0;}}
  }
  if(cx>=0 && cy>=composer.min.y+lh && cy+lh<composer.max.y)line(screen,Pt(cx,cy),Pt(cx,cy+lh-2),Endsquare,Endsquare,0,ink,ZP);
 }
 string(screen,addpt(composer.min,Pt(3,3*lh)),muted,ZP,fixed,"wheel: history  Ctrl-V: paste  button 2: actions");
 paintstatus();
}

void
eresized(int new)
{
 if(new && getwindow(display,Refnone)<0) sysfatal("Gerard getwindow: %r");
 if(settingsactive)settingspaint();else if(fixed)paint();
}

static char*
readlocal(char *name, int *length)
{
 char file[512], *s;
 int fd,n,off;
 snprint(file,sizeof file,"%s/%s",directory,name);
 fd=open(file,OREAD);
 if(fd<0) return nil;
 s=malloc(Maxresponse+1);
 if(s==nil) sysfatal("Gerard snapshot: out of memory");
 off=0;
 while(off<Maxresponse && (n=read(fd,s+off,Maxresponse-off))>0) off+=n;
 close(fd);s[off]=0;
 if(length) *length=off;
 return s;
}

static void
appendtext(char *text, int plain, int kind)
{
 int bytes;
 if(text==nil || !text[0])return;
 bytes=strlen(text);
 if(historybytes+bytes>2097152 || doc.count>65536){
  mdfree(&doc);historybytes=0;top=0;
  mdappend(&doc,"Earlier local scrollback omitted (raw snapshots retained).",1,MdNotice);
 }
 if(mdappend(&doc,text,plain,kind)<0)sysfatal("Gerard history memory");
 historybytes+=bytes;
}
static void
questiontext(int seq)
{
 char name[64],*s;
 if(questioned==seq || seq<=0)return;
 snprint(name,sizeof name,"question.%d",seq);s=readlocal(name,nil);
 if(s){appendtext("You",0,MdHeading);appendtext(s,1,MdText);free(s);questioned=seq;}
}

static void
refresh(void)
{
 char *s, name[64];
 int changed,seq;
 const char *label;
 snprint(name,sizeof name,"/proc/%d/status",parentpid);
 if(access(name,AEXIST)<0){viewabandon(&view);exits(nil);}
 s=readlocal("view.state",nil);
 if(s==nil) return;
 changed=viewupdate(&view,s);free(s);s=nil;
 if(changed==1){
  seq=view.sequence;feedback[0]=0;
  if(literal)toggleraw();
  if(view.pending){strcpy(working,"Working.");started=nsec();questiontext(seq);}
  if(!view.pending && strcmp(view.state,"Idle") && loaded!=seq){
   questiontext(seq);
   snprint(name,sizeof name,"response.%d",seq);
   s=readlocal(name,&rawbytes);
   if(s){
    free(raw);raw=s;appendtext("Assistant",0,MdHeading);
    appendtext(raw,literal,-1);
   }
   snprint(name,sizeof name,"error.%d",seq);s=readlocal(name,nil);
   if(s){appendtext("Client error",0,MdNotice);appendtext(s,1,MdNotice);free(s);}
   snprint(name,sizeof name,"notice.%d",seq);s=readlocal(name,nil);
   if(s){appendtext(s,1,MdNotice);free(s);}
   loaded=seq;
   if(seq>=expected)sending=0;
   layout();top=nrows-Dy(body)/lh+1;if(top<0)top=0;

  }
  paint();
 }
 label=viewtick(&view);
 if(label){strecpy(working,working+sizeof working,label);paintstatus();}
}

static void
copyraw(void)
{
 int fd,n;
 if(raw==nil) return;
 fd=open("/dev/snarf",OWRITE|OTRUNC);
 if(fd>=0){n=rawbytes;if(write(fd,raw,n)==n) strecpy(feedback,feedback+sizeof feedback,"Exact raw response copied to snarf");else strecpy(feedback,feedback+sizeof feedback,"Copy failed");close(fd);}
 else strecpy(feedback,feedback+sizeof feedback,"Cannot open snarf");
 paintstatus();
}

static void
cancel(void)
{
 char file[512];
 int fd;
 if(!view.pending) return;
 snprint(file,sizeof file,"%s/%s/ctl",mountroot,conversation);
 alarm(5000);
 fd=open(file,OWRITE);
 if(fd<0 || write(fd,"cancel",6)!=6)
  strecpy(feedback,feedback+sizeof feedback,"Cancellation failed; outcome unchanged");
 else{
  viewabandon(&view);
  strecpy(feedback,feedback+sizeof feedback,"Result abandoned; backend worker may continue until cleanup");
 }
 if(fd>=0) close(fd);
 alarm(0);
 paintstatus();
}

static void
quitchat(void)
{
 char file[512];int fd,n;
 snprint(file,sizeof file,"%s/%s/ctl",mountroot,conversation);
 alarm(5000);fd=open(file,OWRITE);n=fd<0?-1:write(fd,"close",5);
 if(fd>=0)close(fd);alarm(0);
 if(n!=5){strcpy(feedback,"Close failed/unknown; not retried. Use rio close.");paintstatus();return;}
 exits(nil);
}

static MdDoc history;
static void
toggleraw(void)
{
 if(!literal){
  if(raw==nil)return;
  history=doc;memset(&doc,0,sizeof doc);
  if(mdparse(raw,&doc,1)<0)sysfatal("Gerard raw memory");literal=1;
 }else{mdfree(&doc);doc=history;memset(&history,0,sizeof history);literal=0;}
 top=0;paint();
}
static void
sendinput(void)
{
 int n,wrote;unsigned char *packet;
 if(!draft[0])return;
 if(sending || view.pending){strcpy(feedback,"Request still pending; draft retained");paint();return;}
 if(literal)toggleraw();
 n=strlen(draft);packet=malloc(n+4);if(packet==nil)return;
 packet[0]=0;packet[1]=0;packet[2]=n>>8;packet[3]=n;memcpy(packet+4,draft,n);
 wrote=write(inputfd,packet,n+4);free(packet);
 if(wrote!=n+4){close(inputfd);inputfd=-1;sending=1;strcpy(feedback,"Input disconnected; outcome unknown; not retried");paint();return;}
 draft[0]=0;cursor=0;sending=1;expected=view.sequence+1;
 strcpy(working,"Working.");strcpy(feedback,"Submitting…");paint();
}
static void
pasteinput(void)
{
 char *text;int fd,n;
 text=malloc(16386);if(text==nil)return;
 fd=open("/dev/snarf",OREAD);
 if(fd<0){free(text);strcpy(feedback,"Cannot open snarf");return;}
 n=readn(fd,text,16385);close(fd);
 if(n<0)strcpy(feedback,"Paste read failed");
 else if(n>16384)strcpy(feedback,"Paste exceeds 16384 bytes; draft unchanged");
 else{text[n]=0;if(viewinsert(draft,sizeof draft,&cursor,text)<0)strcpy(feedback,"Question exceeds 16384 bytes; draft unchanged");}
 free(text);
}

static void
actions(Mouse *mouse)
{
 static char *items[]={"send", "paste", "copy latest raw", "toggle latest raw", "abandon result", "pan code left", "pan code right", "quit chat", nil};
 static Menu menu={items};
 switch(emenuhit(2,mouse,&menu)){
 case 0:sendinput();break;
 case 1:pasteinput();break;
 case 2:copyraw();break;
 case 3:toggleraw();break;
 case 4:cancel();break;
 case 5:horizontal-=8;if(horizontal<0)horizontal=0;break;
 case 6:horizontal+=8;break;
 case 7:quitchat();break;
 }
}

void
responseviewer(char *dir, char *root, char *id, int ready, int parent, int input)
{
 Event e;
 ulong timer,kind;
 int page, opened;
 char *spec;
 inputfd=input;directory=dir;mountroot=root;conversation=id;parentpid=parent;loaded=-1;viewinit(&view);
 alarm(0);
 spec=getenv("GERARD_RESPONSE_SPEC");
 {char *here=getenv("GERARD_CHAT_HERE");opened=here?0:newwindow(spec?spec:"-dx 860 -dy 620");free(here);}free(spec);
 if(opened<0 || initdraw(nil,nil,"Gerard — chat")<0){
  write(ready,"0",1);close(ready);exits("draw");
 }
 /* A known fixed font, never a proportional environment-selected font. */
 fixed=openfont(display,"/lib/font/bit/lucm/unicode.9.font");
 if(fixed==nil) fixed=font;
 if(stringwidth(fixed,"i")!=stringwidth(fixed,"W")){
  fprint(2,"Gerard needs a fixed-width response font\n");write(ready,"0",1);close(ready);exits("font");
 }
 ink=display->black;
 blue=allocimage(display,Rect(0,0,1,1),screen->chan,1,0x174b80ff);
 muted=allocimage(display,Rect(0,0,1,1),screen->chan,1,0x555555ff);
 shade=allocimage(display,Rect(0,0,1,1),screen->chan,1,0xeeeeeeff);
 noticebg=allocimage(display,Rect(0,0,1,1),screen->chan,1,0xfff0c0ff);
 if(!blue || !muted || !shade || !noticebg) sysfatal("Gerard colors: %r");
 lh=fixed->height+3;
 einit(Emouse|Ekeyboard);timer=etimer(0,450);
 write(ready,"1",1);close(ready);
 paint();
 for(;;){
  kind=event(&e);
  page=Dy(body)/lh-1; if(page<1) page=1;
  if(kind==timer){refresh();continue;}
  if(kind==Ekeyboard){
   feedback[0]=0;
   switch(e.kbdc){
   case '\n':sendinput();continue;
   case 0x1b:strcpy(feedback,"Button 2: copy/raw/cancel/quit; Ctrl-C: abandon result");break;
   case 0x03:cancel();continue;
   case 0x16:pasteinput();break;
   case 0x0e:viewinsert(draft,sizeof draft,&cursor,"\n");break;
   case 0x08: viewedit(draft,&cursor,-1);break;
   case 0x7f: viewedit(draft,&cursor,1);break;
   case 0x15:draft[0]=0;cursor=0;break;
   case 0x01:cursor=0;break;
   case 0x05:cursor=strlen(draft);break;
   case Kleft:viewedit(draft,&cursor,-2);break;
   case Kright:viewedit(draft,&cursor,2);break;
   case Kup:top-=1;break;
   case Kdown:top+=1;break;
   case Kpgup:top-=page;break;
   case Kpgdown:top+=page;break;
   case Khome:top=0;break;
   case Kend:top=nrows-page;break;
   default:
    if(e.kbdc>=32 && !(e.kbdc>=0xF000 && e.kbdc<=0xF8FF)){char bytes[UTFmax+1];int n;Rune r;r=e.kbdc;n=runetochar(bytes,&r);bytes[n]=0;if(viewinsert(draft,sizeof draft,&cursor,bytes)<0)strcpy(feedback,"Question exceeds 16384 bytes");}
    break;
   }
  }else if(kind==Emouse){
   if(e.mouse.buttons&8) top-=3;
   if(e.mouse.buttons&16) top+=3;
   /* Middle-button menu follows native selection convention. */
   if((e.mouse.buttons&2) && !(previousbuttons&2)){
    actions(&e.mouse);
   }
   previousbuttons=e.mouse.buttons;
  }
  if(top<0) top=0;
  if(horizontal<0) horizontal=0;
  paint();
 }
}

/* Human-only startup configuration. No model tool or shell command path. */
static char *settingnames[]={"network","audio","plumbing"};
static char *settinglabels[]={"Guest networking","Audio I/O and mixer","Shared plumbing"};
static int settingon[3], settingoriginal[3], settingoptional[3], settingstartup;
static char settingpolicy[3][32], settingbackend[64], settingdeadline[64], settingerror[128];
static Rectangle settingrows[3], settingapply;

static void
settingspaint(void)
{
 int i,y;char text[256];
 draw(screen,screen->r,display->white,nil,ZP);
 string(screen,addpt(screen->r.min,Pt(12,10)),display->black,ZP,font,settingstartup?"Gerard — new workspace settings":"Gerard — current workspace settings");
 for(i=0;i<3;i++){
  y=screen->r.min.y+48+i*36;
  settingrows[i]=Rect(screen->r.min.x+10,y,screen->r.max.x-10,y+30);
  snprint(text,sizeof text,"[%s] %s: %s%s",settingon[i]?"x":" ",settinglabels[i],settingpolicy[i],settingstartup&&settingoptional[i]?" (click to change)":" (fixed)");
  string(screen,Pt(settingrows[i].min.x+4,y+5),display->black,ZP,font,text);
 }
 snprint(text,sizeof text,"Backend: %s",settingbackend);string(screen,addpt(screen->r.min,Pt(14,166)),display->black,ZP,font,text);
 snprint(text,sizeof text,"Task deadline: %s (host setting)",settingdeadline);string(screen,addpt(screen->r.min,Pt(14,190)),display->black,ZP,font,text);
 string(screen,addpt(screen->r.min,Pt(14,214)),display->black,ZP,font,settingerror[0]?settingerror:settingstartup?"Plumbing shares the launching desktop's routing rules.":"Open a new workspace to change startup permissions.");
 settingapply=Rect(screen->r.min.x+12,screen->r.min.y+248,screen->r.max.x-12,screen->r.min.y+280);
 draw(screen,settingapply,display->black,nil,ZP);
 string(screen,addpt(settingapply.min,Pt(8,6)),display->white,ZP,font,settingstartup?"Start workspace (Enter); Esc cancels":"Close (Enter/Esc); backend: /backend NAME");
 flushimage(display,1);
}
static int
settingread(char *root, char *id, char *name, char *buf, int capacity)
{
 char file[512];int fd,n;
 snprint(file,sizeof file,"%s/%s/%s",root,id,name);
 alarm(5000);fd=open(file,OREAD);
 if(fd<0){alarm(0);return -1;}
 n=readn(fd,buf,capacity-1);close(fd);alarm(0);
 if(n<0)return -1;buf[n]=0;return n;
}
int
gerardsettings(char *root, char *id, int startup)
{
 int p[2],pid,i,fd,n,oldbuttons,apply,cancel;char result,buf[32768],file[512],*value;
 Event e;
 if(pipe(p)<0)return -1;
 pid=rfork(RFPROC|RFFDG|RFNAMEG|RFNOTEG|RFNOWAIT);
 if(pid!=0){
  close(p[1]);if(pid<0){close(p[0]);return -1;}
  alarm(0);n=read(p[0],&result,1);close(p[0]);
  return n==1 && result=='1'?1:n==1 && result=='E'?-1:0;
 }
 close(p[0]);alarm(0);notify(settingsnote);settingsactive=1;settingstartup=startup;
 for(i=0;i<3;i++){
  strcpy(settingpolicy[i],"unavailable");
  if(settingread(root,id,settingnames[i],buf,sizeof buf)>0 && viewchoice(buf,settingpolicy[i],&settingon[i])==0){
   settingoriginal[i]=settingon[i];settingoptional[i]=!strcmp(settingpolicy[i],"optional");
  }else{strcpy(settingpolicy[i],"unavailable");settingon[i]=settingoptional[i]=0;}
 }
 strcpy(settingbackend,"unavailable");
 if(settingread(root,id,"backend",buf,sizeof buf)>0){buf[strcspn(buf,"\n")]=0;strecpy(settingbackend,settingbackend+sizeof settingbackend,buf);}
 strcpy(settingdeadline,"unknown");
 if(settingread(root,id,"capabilities",buf,sizeof buf)>0 && (value=strstr(buf,"\"timeout_seconds\""))!=nil && (value=strchr(value,':'))!=nil){
  value++;while(*value==' ')value++;
  if(!strncmp(value,"null",4))strcpy(settingdeadline,"none");
  else{n=0;while(n<32 && ((value[n]>='0' && value[n]<='9') || value[n]=='.' || value[n]=='e' || value[n]=='E' || value[n]=='+' || value[n]=='-'))n++;
   if(n){value[n]=0;snprint(settingdeadline,sizeof settingdeadline,"%s seconds",value);}}
 }
 if(newwindow("-dx 620 -dy 330")<0 || initdraw(nil,nil,"Gerard — settings")<0){write(p[1],"E",1);close(p[1]);exits("settings draw");}
 einit(Emouse|Ekeyboard);oldbuttons=0;settingspaint();
 for(;;){
  n=event(&e);apply=cancel=0;
  if(n==Ekeyboard){
   if(e.kbdc=='\n' && !settingerror[0])apply=1;
   if(e.kbdc==0x1b)cancel=1;
   if(startup && (i=e.kbdc=='n'?0:e.kbdc=='a'?1:e.kbdc=='p'?2:-1)>=0 && settingoptional[i])settingon[i]=!settingon[i];
  }else if(n==Emouse){
   if((e.mouse.buttons&1) && !(oldbuttons&1)){
    for(i=0;i<3;i++)if(startup && settingoptional[i] && ptinrect(e.mouse.xy,settingrows[i]))settingon[i]=!settingon[i];
    if(ptinrect(e.mouse.xy,settingapply) && !settingerror[0])apply=1;
   }
   oldbuttons=e.mouse.buttons;
  }
  if(cancel || apply){
   result=apply?'1':'0';
   if(apply && startup)for(i=0;i<3;i++)if(settingoptional[i] && settingon[i]!=settingoriginal[i]){
    snprint(file,sizeof file,"%s/%s/%s",root,id,settingnames[i]);
    alarm(5000);fd=open(file,OWRITE);value=settingon[i]?"on":"off";
    if(fd<0 || write(fd,value,strlen(value))!=strlen(value))result='0';
    if(fd>=0)close(fd);alarm(0);
    if(result=='0')break; /* unknown write is not retried; discard this conversation */
   }
   if(result=='0' && apply){
    strcpy(settingerror,"Settings write failed/unknown; not retried. Esc to cancel.");settingspaint();continue;
   }
   write(p[1],&result,1);close(p[1]);
   fd=open("/dev/wctl",OWRITE);if(fd>=0){write(fd,"delete",6);close(fd);}
   exits(nil);
  }
  settingspaint();
 }
}
