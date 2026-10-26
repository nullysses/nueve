/* A focused libdraw response surface. Console remains the input/command client. */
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
static char feedback[160];
static Rectangle body, header;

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
 cap=raw ? strlen(raw)*2+2 : 2;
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
 char buf[256];
 draw(screen,header,shade,nil,ZP);
 if(view.pending)
  snprint(buf,sizeof buf,"%s   x: abandon result (worker may continue)",working);
 else if(feedback[0]) snprint(buf,sizeof buf,"%s",feedback);
 else snprint(buf,sizeof buf,"%s   %s   %d/%d", view.state, literal?"Raw":"Markdown", top+1,total);
 string(screen,addpt(header.min,Pt(8,3)),ink,ZP,fixed,buf);
 string(screen,addpt(header.min,Pt(8,lh+3)),muted,ZP,fixed,"Questions: type at you> in Gerard — input.");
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
 body=Rect(screen->r.min.x+8,header.max.y+5,screen->r.max.x-8,screen->r.max.y-lh-5);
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
 string(screen,Pt(screen->r.min.x+8,screen->r.max.y-lh-2),muted,ZP,fixed,"wheel/arrows: scroll  c: copy raw  r: raw  x: cancel  q: close view");
 paintstatus();
}

void
eresized(int new)
{
 if(new && getwindow(display,Refnone)<0) sysfatal("Gerard getwindow: %r");
 if(fixed) paint();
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
refresh(void)
{
 char *s, name[64];
 int changed,seq;
 const char *label;
 snprint(name,sizeof name,"/proc/%d/status",parentpid);
 if(access(name,AEXIST)<0){viewabandon(&view);exits(nil);}
 s=readlocal("view.state",nil);
 if(s==nil) return;
 changed=viewupdate(&view,s);
 if(changed==1){
  seq=view.sequence;feedback[0]=0;
  if(view.pending) strcpy(working,"Working.");
  if(!view.pending && strcmp(view.state,"Idle") && loaded!=seq){
   snprint(name,sizeof name,strcmp(view.state,"Error")==0?"error.%d":"response.%d",seq);
   free(raw);raw=readlocal(name,&rawbytes);
   mdfree(&doc);
   if(raw){
    loaded=seq;top=horizontal=0;
    if(mdparse(raw,&doc,literal || !strcmp(view.state,"Error"))<0) sysfatal("Gerard Markdown memory");
   }else strecpy(feedback,feedback+sizeof feedback,"Response snapshot unavailable; see input console");
  }
  paint();
 }
 free(s);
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

void
responseviewer(char *dir, char *root, char *id, int ready, int parent)
{
 Event e;
 ulong timer,kind;
 int page, opened;
 char *spec;
 directory=dir;mountroot=root;conversation=id;parentpid=parent;loaded=-1;viewinit(&view);
 alarm(0);
 spec=getenv("GERARD_RESPONSE_SPEC");
 opened=newwindow(spec?spec:"-dx 860 -dy 620");free(spec);
 if(opened<0 || initdraw(nil,nil,"Gerard — responses")<0){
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
   case 'q':exits(nil);
   case 'c':copyraw();continue;
   case 'x':cancel();continue;
   case 'r':literal=!literal;if(raw){mdfree(&doc);if(mdparse(raw,&doc,literal)<0) sysfatal("Markdown memory");}top=0;break;
   case Kup:top-=1;break;
   case Kdown:top+=1;break;
   case Kpgup:top-=page;break;
   case Kpgdown:case ' ':top+=page;break;
   case Khome:top=0;break;
   case Kend:top=nrows-page;break;
   case Kleft:horizontal-=8;break;
   case Kright:horizontal+=8;break;
   }
  }else if(kind==Emouse){
   if(e.mouse.buttons&8) top-=3;
   if(e.mouse.buttons&16) top+=3;
   /* Middle-button menu follows native selection convention. */
   if((e.mouse.buttons&2) && !(previousbuttons&2)){
    static char *items[]={"copy raw", "toggle raw", "abandon result", nil};
    static Menu menu={items};
    switch(emenuhit(2,&e.mouse,&menu)){
    case 0:copyraw();break;
    case 1:literal=!literal;if(raw){mdfree(&doc);mdparse(raw,&doc,literal);}top=0;break;
    case 2:cancel();break;
    }
   }
   previousbuttons=e.mouse.buttons;
  }
  if(top<0) top=0;
  if(horizontal<0) horizontal=0;
  paint();
 }
}
