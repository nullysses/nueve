/* Native chat: event-driven composer and local scrollback; inference stays in parent. */
#include <u.h>
#include <libc.h>
#include <draw.h>
#include <event.h>
#include <keyboard.h>
#include "markdown.h"
#include "viewstate.h"
#include "emoji.h"

enum { Maxresponse=262144, EmojiPixels=16, EmojiCacheSize=128, MaxGuestCommand=384, MaxSelection=16384 };
static char *directory, *mountroot, *conversation, *raw;
static int rawbytes, parentpid;
static MdDoc doc;
static Image *ink, *blue, *muted, *shade, *noticebg, *selectbg;
static Font *fixed;
static Font *emojifont;
static Emojidb *emojidb;
static char emojiroot[512];
typedef struct EmojiImage EmojiImage;
struct EmojiImage { Emoji *entry; Image *image; ulong used; };
static EmojiImage emojiimages[EmojiCacheSize];
static ulong emojiclock;
static int top, horizontal, literal, loaded, total, lh, previousbuttons;
static ViewState view;
static char working[16];
static vlong started;
static char feedback[160];
static int backendmodal;
static char backendtarget[33];
static Rectangle backendyes, backendno;
static int selecting, selection, anchorline, anchoroff, endline, endoff;
static int guestaction;
static void toggleraw(void);
static void sendrun(int, int);
static void settingspaint(void);
static int isbackendreset(char*, char*);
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
static int cell(char*, Rune*);
static Emoji *matchemoji(MdLine*, int, int*);

static int
poscmp(int al, int ao, int bl, int bo)
{
	if(al!=bl)return al<bl?-1:1;
	return ao<bo?-1:ao>bo?1:0;
}

static int
selected(int line, int offset)
{
	int c;
	if(!selection)return 0;
	c=poscmp(anchorline,anchoroff,endline,endoff);
	if(c<=0)return poscmp(line,offset,anchorline,anchoroff)>=0 && poscmp(line,offset,endline,endoff)<0;
	return poscmp(line,offset,endline,endoff)>=0 && poscmp(line,offset,anchorline,anchoroff)<0;
}

static int
textoffset(Row *row, int px)
{
	MdLine *l;
	int j,n,x,step,k,eb,spaces;
	Rune r;
	Emoji *emoji;
	l=&doc.lines[row->line];x=body.min.x;
	if(l->kind==MdCode || l->kind==MdPre)x-=horizontal*stringwidth(fixed," ");
	k=0;
	for(j=row->begin;j<row->end;j+=n){
		emoji=matchemoji(l,j,&eb);
		if(emoji){n=eb;step=EmojiPixels;k++;}
		else{
			n=cell(l->text+j,&r);
			if(r=='\t'){spaces=8-(k%8);step=spaces*stringwidth(fixed," ");if(px<x+step/2)return j;x+=step;k+=spaces;continue;}
			step=runestringnwidth(fixed,&r,1);k++;
		}
		if(px<x+step/2)return j;
		x+=step;
	}
	return row->end;
}

static void
selectpoint(Point p, int start)
{
	int index;
	Row *row;
	if(!ptinrect(p,body) || lh<1)return;
	index=top+(p.y-body.min.y)/lh;
	if(index<0 || index>=nrows)return;
	row=&rows[index];if(row->line<0)return;
	if(start){anchorline=row->line;anchoroff=textoffset(row,p.x);endline=anchorline;endoff=anchoroff;selecting=1;selection=0;}
	else if(selecting){endline=row->line;endoff=textoffset(row,p.x);selection=poscmp(anchorline,anchoroff,endline,endoff)!=0;}
}

static int
cell(char *s, Rune *r)
{
 int n;
 n=chartorune(r,s);
 return n>0 ? n : 1;
}

/* Only catalogued emoji become artwork. Code and preformatted rows remain
 * literal, and the source response buffer is never changed. */
static Emoji*
matchemoji(MdLine *line, int offset, int *nbytes)
{
	*nbytes=0;
	if(emojidb==nil || line->kind==MdCode || line->kind==MdPre || line->kind==MdNotice ||
	   (line->style!=nil && (line->style[offset]&MdMono)))
		return nil;
	return emojimatch(emojidb,line->text+offset,nbytes);
}

static Image*
emojiimage(Emoji *entry)
{
	char *path;
	int i,slot,fd;
	ulong oldest;
	Image *image;
	for(i=0;i<EmojiCacheSize;i++)
		if(emojiimages[i].entry==entry){emojiimages[i].used=++emojiclock;return emojiimages[i].image;}
	slot=0;oldest=~0UL;
	for(i=0;i<EmojiCacheSize;i++){
		if(emojiimages[i].entry==nil){slot=i;oldest=0;break;}
		if(emojiimages[i].used<oldest){oldest=emojiimages[i].used;slot=i;}
	}
	if(emojiimages[slot].image!=nil)freeimage(emojiimages[slot].image);
	emojiimages[slot].entry=entry;emojiimages[slot].image=nil;emojiimages[slot].used=++emojiclock;
	path=emojiiconpath(emojiroot,entry,EmojiPixels,8);
	if(path==nil)return nil;
	fd=open(path,OREAD);free(path);
	if(fd<0)return nil;
	image=readimage(display,fd,0);close(fd);
	if(image!=nil && (Dx(image->r)!=EmojiPixels || Dy(image->r)!=EmojiPixels)){freeimage(image);image=nil;}
	emojiimages[slot].image=image;
	return image;
}

static void
emojiinit(char *root, char *id, int readconfig)
{
	char file[600], config[4096], fontpath[600], *fields[8];
	int fd,n;
	if(emojidb!=nil)
		return;
	strecpy(emojiroot,emojiroot+sizeof emojiroot,"/usr/glenda/nueve/gerard-emoji-runtime/gerard-emoji");
	/* Reading workspace-config freezes startup permissions. The startup
	 * selector must render before those permissions are written, so use the
	 * known default asset path there. Established views may use the selected
	 * workspace path. */
	if(readconfig){
		snprint(file,sizeof file,"%s/%s/workspace-config",root,id);
		fd=open(file,OREAD);
		if(fd>=0){
			n=readn(fd,config,sizeof config-1);close(fd);
			if(n>0){
				config[n]=0;
				if(tokenize(config,fields,nelem(fields))>=4 && fields[3][0]=='/')
					snprint(emojiroot,sizeof emojiroot,"%s/gerard-emoji-runtime/gerard-emoji",fields[3]);
			}
		}
	}
	emojidb=emojiopen(emojiroot);
	if(emojidb==nil)return; /* Work normally when the data kit is not installed. */
	snprint(fontpath,sizeof fontpath,"%s/fonts/16/sequence.font",emojiroot);
	emojifont=openfont(display,fontpath);
}

static void
emojifree(void)
{
	int i;
	for(i=0;i<EmojiCacheSize;i++)if(emojiimages[i].image!=nil){freeimage(emojiimages[i].image);emojiimages[i].image=nil;}
	if(emojifont!=nil){freefont(emojifont);emojifont=nil;}
	if(emojidb!=nil){emojiclose(emojidb);emojidb=nil;}
}

static void
layout(void)
{
	int i, j, begin, x, width, n, step, cap, emojiBytes;
 Rune r;
 MdLine *l;
	Emoji *emoji;
	cap=2;for(i=0;i<doc.count;i++)cap+=strlen(doc.lines[i].text)+2;
 free(rows); rows=malloc(cap*sizeof(Row)); nrows=0;
 if(rows==nil) sysfatal("Gerard rows: out of memory");
 width=Dx(body)-20;
 if(width<40) width=40;
 for(i=0;i<doc.count;i++){
  l=&doc.lines[i];
  if(l->runnable && (i==0 || !doc.lines[i-1].runnable || doc.lines[i-1].runid!=l->runid)){
   rows[nrows].line=-1;rows[nrows].begin=i;rows[nrows].end=l->runid;nrows++;
  }
  begin=0; x=0;
  for(j=0;l->text[j];j+=n){
			emoji=matchemoji(l,j,&emojiBytes);
			if(emoji!=nil){
				n=emojiBytes;
				if((emojifont!=nil && emoji->glyph!=0) || emojiimage(emoji)!=nil)step=EmojiPixels;
				else step=stringwidth(fixed,emoji->utf8);
			}
			else{
				n=cell(l->text+j,&r);
				step=r=='\t' ? (8-(x/stringwidth(fixed," "))%8)*stringwidth(fixed," ") : runestringnwidth(fixed,&r,1);
			}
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

/* Eight 64px cells: idle/happy, thinking loop, typing loop. BGR bytes
 * match Plan 9 RGB24 channel storage; all animation stays local to libdraw. */
static Image *mascot;
static void
mascotinit(char *root)
{
 char path[512];uchar *pixels;int fd,n;
 snprint(path,sizeof path,"%s/mascot.bgr",root);
 fd=open(path,OREAD);if(fd<0)return;
 pixels=malloc(256*128*3);if(pixels==nil){close(fd);return;}
 n=readn(fd,pixels,256*128*3);close(fd);
 if(n==256*128*3){
  mascot=allocimage(display,Rect(0,0,256,128),RGB24,0,DNofill);
  if(mascot!=nil && loadimage(mascot,mascot->r,pixels,n)!=n){freeimage(mascot);mascot=nil;}
 }
 free(pixels);
}
static void
mascotpaint(void)
{
 Rectangle r;int frame;vlong tick;
 r=Rect(header.max.x-68,header.min.y+3,header.max.x-4,header.min.y+67);
 draw(screen,r,display->white,nil,ZP);
 frame=0;
 if(view.pending){
  tick=(nsec()-started)/450000000LL;
  frame=((tick/12)%2?5:2)+tick%3;
 }else if(!strcmp(view.state,"Done"))frame=1;
 if(mascot!=nil)draw(screen,r,mascot,nil,Pt((frame%4)*64,(frame/4)*64));
 else string(screen,addpt(r.min,Pt(8,24)),display->black,ZP,font,"Gerard");
}

static char modelname[192]="model unknown";
static void
refreshmodel(void)
{
 char path[512];int fd,n;
 if(mountroot==nil || conversation==nil)return;
 snprint(path,sizeof path,"%s/%s/model",mountroot,conversation);
 fd=open(path,OREAD);if(fd<0)return;
 n=read(fd,modelname,sizeof modelname-1);close(fd);
 if(n>0){modelname[n]=0;modelname[strcspn(modelname,"\n")]=0;}
}

static void
paintstatus(void)
{
 char buf[256];long elapsed;
 draw(screen,header,shade,nil,ZP);
 if(view.pending){
  elapsed=(nsec()-started)/1000000000;
  if(guestaction)snprint(buf,sizeof buf,"%s  %ldm%02lds  job continues",working,elapsed/60,elapsed%60);
  else snprint(buf,sizeof buf,"%s  %ldm%02lds",working,elapsed/60,elapsed%60);
 }
 else if(feedback[0]) snprint(buf,sizeof buf,"%s",feedback);
 else snprint(buf,sizeof buf,"%s   %s   %d/%d", view.state, literal?"Raw":"Markdown", top+1,total);
 string(screen,addpt(header.min,Pt(8,3)),ink,ZP,fixed,buf);
 string(screen,addpt(header.min,Pt(8,lh+3)),muted,ZP,fixed,modelname);
 mascotpaint();
 flushimage(display,1);
}

/* Capture all keyboard input until the user explicitly keeps or clears the
 * model context. This is a modal confirmation, not a model-visible request. */
static void
paintbackendmodal(void)
{
	int width,height,x,y;
	width=Dx(screen->r)-20;if(width>520)width=520;if(width<200)width=200;
	height=6*lh+18;if(height>Dy(screen->r)-8)height=Dy(screen->r)-8;
	x=screen->r.min.x+(Dx(screen->r)-width)/2;
	y=screen->r.min.y+(Dy(screen->r)-height)/2;
	draw(screen,Rect(x,y,x+width,y+height),noticebg,nil,ZP);
	string(screen,Pt(x+10,y+6),ink,ZP,fixed,"Switch backend?");
	string(screen,Pt(x+10,y+6+lh),ink,ZP,fixed,"Switch to backend:");
	string(screen,Pt(x+10,y+6+2*lh),ink,ZP,fixed,backendtarget);
	string(screen,Pt(x+10,y+6+3*lh),ink,ZP,fixed,"This clears Nueve model history.");
	string(screen,Pt(x+10,y+6+4*lh),ink,ZP,fixed,"Visible scrollback remains.");
	backendyes=Rect(x+8,y+height-lh-7,x+(width*2)/3,y+height-3);
	backendno=Rect(backendyes.max.x+4,backendyes.min.y,x+width-8,backendyes.max.y);
	draw(screen,backendyes,shade,nil,ZP);draw(screen,backendno,shade,nil,ZP);
	string(screen,Pt(backendyes.min.x+4,backendyes.min.y+1),ink,ZP,fixed,"Reset + switch");
	string(screen,Pt(backendno.min.x+4,backendno.min.y+1),ink,ZP,fixed,"Cancel");
	flushimage(display,1);
}

static void
paint(void)
{
	int i,j,n,x,y,k,step,emojiBytes;
 Rune r;
 Row *row;
 MdLine *l;
 Image *color;
	Image *mask;
	Emoji *emoji;
	Rune glyph[2];
 Rectangle clip;
 char buf[UTFmax+1];
 draw(screen,screen->r,display->white,nil,ZP);
 header=Rect(screen->r.min.x,screen->r.min.y,screen->r.max.x,screen->r.min.y+(2*lh+6>70?2*lh+6:70));
 composer=Rect(screen->r.min.x+8,screen->r.max.y-3*lh-12,screen->r.max.x-8,screen->r.max.y-5);
 if(composer.min.y<header.max.y+2*lh)composer.min.y=header.max.y+2*lh;
 body=Rect(screen->r.min.x+8,header.max.y+5,screen->r.max.x-8,composer.min.y-6);
 if(Dy(body)<lh) body.max.y=body.min.y+lh;
 layout();
 clip=screen->clipr; replclipr(screen,0,body);
 y=body.min.y;
 for(i=top;i<nrows && y+lh<=body.max.y;i++,y+=lh){
			row=&rows[i];
			if(row->line<0){
			 draw(screen,Rect(body.min.x,y,body.max.x,y+lh),noticebg,nil,ZP);
				 string(screen,Pt(body.min.x+5,y+1),muted,ZP,fixed,"rc command:");
			 {
			  Rectangle b;int bytes;
			  bytes=0;for(k=row->begin;k<doc.count && doc.lines[k].runnable && doc.lines[k].runid==row->end;k++)bytes+=strlen(doc.lines[k].text)+(k+1<doc.count && doc.lines[k+1].runnable && doc.lines[k+1].runid==row->end?1:0);
				  b=Rect(body.max.x-116,y+1,body.max.x-62,y+lh-1);
			  draw(screen,b,blue,nil,ZP);
				  string(screen,Pt(b.min.x+5,b.min.y+1),display->white,ZP,fixed,"Snarf");
				  b=Rect(body.max.x-56,y+1,body.max.x-4,y+lh-1);
				  draw(screen,b,bytes<=MaxGuestCommand?blue:muted,nil,ZP);
				  string(screen,Pt(b.min.x+4,b.min.y+1),display->white,ZP,fixed,"Window");
			 }
			 continue;
			}
			l=&doc.lines[row->line];
  if(l->kind==MdCode || l->kind==MdPre || l->kind==MdNotice)
   draw(screen,Rect(body.min.x,y,body.max.x,y+lh),l->kind==MdNotice?noticebg:shade,nil,ZP);
  x=body.min.x;
  if(l->kind==MdCode || l->kind==MdPre) x-=horizontal*stringwidth(fixed," ");
  k=0;
  for(j=row->begin;j<row->end;j+=n){
		emoji=matchemoji(l,j,&emojiBytes);
		if(emoji!=nil){
			n=emojiBytes;step=EmojiPixels;
			if(selected(row->line,j))draw(screen,Rect(x,y,x+step,y+lh),selectbg,nil,ZP);
			if(emojifont!=nil && emoji->glyph!=0){
				glyph[0]=emoji->glyph;glyph[1]=0;
				runestring(screen,Pt(x,y+(lh-EmojiPixels)/2),ink,ZP,emojifont,glyph);
			}else if((mask=emojiimage(emoji))!=nil){
				draw(screen,Rect(x,y+(lh-EmojiPixels)/2,x+EmojiPixels,y+(lh+EmojiPixels)/2),ink,mask,mask->r.min);
			}else{
				step=stringwidth(fixed,emoji->utf8);
				string(screen,Pt(x,y),ink,ZP,fixed,emoji->utf8);
			}
			x+=step;k++;continue;
		}
   n=cell(l->text+j,&r);
   if(r=='\t'){
    step=8-k%8;
    if(selected(row->line,j))draw(screen,Rect(x,y,x+step*stringwidth(fixed," "),y+lh),selectbg,nil,ZP);
    x+=step*stringwidth(fixed," "); k+=step; continue;
   }
   memcpy(buf,l->text+j,n);buf[n]=0;
   step=stringwidth(fixed,buf); k++;
   color=l->kind==MdNotice ? muted : (l->kind==MdHeading || (l->style[j]&(MdLink|MdItalic)))?blue:ink;
   if(l->style[j]&MdMono) draw(screen,Rect(x,y,x+step,y+lh),shade,nil,ZP);
   if(selected(row->line,j))draw(screen,Rect(x,y,x+step,y+lh),selectbg,nil,ZP);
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
 paintstatus();
 if(backendmodal)paintbackendmodal();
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
  mdfree(&doc);historybytes=0;top=0;selection=selecting=0;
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
 if(s){
  guestaction=!strcmp(s,"Run clicked rc block in the selected 9front guest workspace.");
  if(!guestaction){appendtext("You",0,MdHeading);appendtext(s,1,MdText);}
  free(s);questioned=seq;
 }
}

static void
refresh(void)
{
	char *s, *question, *notice, name[64];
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
   snprint(name,sizeof name,"question.%d",seq);question=readlocal(name,nil);
   snprint(name,sizeof name,"notice.%d",seq);notice=readlocal(name,nil);
   if(isbackendreset(question,notice)){
    questiontext(seq);backendmodal=1;loaded=seq;
    if(seq>=expected)sending=0;
			if(question!=nil)free(question);
			if(notice!=nil)free(notice);
			layout();paint();return;
   }
		if(question!=nil)free(question);
		if(notice!=nil)free(notice);
   refreshmodel();
   questiontext(seq);
   snprint(name,sizeof name,"response.%d",seq);
   s=readlocal(name,&rawbytes);
   if(s){
    /* The kit may have been installed after this client started. Retry once
     * for a completed response, not on every animation/paint tick. */
    emojiinit(mountroot,conversation,1);
    if(emojifont!=nil && emojifont->height+3>lh)lh=emojifont->height+3;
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
copyselection(void)
{
	char *buf;int i,a,b,n,used,lo,hi,fd;
	if(!selection){strecpy(feedback,feedback+sizeof feedback,"Select chat text by dragging with button 1 first");paintstatus();return;}
	buf=malloc(MaxSelection+1);if(buf==nil){strecpy(feedback,feedback+sizeof feedback,"Selection copy: out of memory");paintstatus();return;}
	used=0;
	if(poscmp(anchorline,anchoroff,endline,endoff)<=0){lo=anchorline;hi=endline;}else{lo=endline;hi=anchorline;}
	for(i=lo;i<=hi && i<doc.count;i++){
		if(poscmp(anchorline,anchoroff,endline,endoff)<=0){
			a=i==anchorline?anchoroff:0;b=i==endline?endoff:strlen(doc.lines[i].text);
		}else{
			a=i==endline?endoff:0;b=i==anchorline?anchoroff:strlen(doc.lines[i].text);
		}
		if(a>b){n=a;a=b;b=n;}
		if(a<0)a=0;if(b>(int)strlen(doc.lines[i].text))b=strlen(doc.lines[i].text);
		n=b-a;if(n<0)n=0;
		if(used+n+(i<hi?1:0)>MaxSelection){strecpy(feedback,feedback+sizeof feedback,"Selection exceeds 16384 bytes");free(buf);paintstatus();return;}
		memcpy(buf+used,doc.lines[i].text+a,n);used+=n;
		if(i<hi)buf[used++]='\n';
	}
	fd=open("/dev/snarf",OWRITE|OTRUNC);
	if(fd>=0){n=write(fd,buf,used);close(fd);strecpy(feedback,feedback+sizeof feedback,n==used?"Selected chat text copied to snarf":"Copy failed");}
	else strecpy(feedback,feedback+sizeof feedback,"Cannot open snarf");
	free(buf);paintstatus();
}

/* Copy the complete rendered code block without dispatching a guest action. */
static void
snarfblock(int first)
{
 char *text;int i,n,used,size,runid,fd;
 if(first<0 || first>=doc.count)return;
 runid=doc.lines[first].runid;size=1;
 for(i=first;i<doc.count && doc.lines[i].runnable && doc.lines[i].runid==runid;i++)size+=strlen(doc.lines[i].text)+1;
 text=malloc(size);if(text==nil)return;
 used=0;
 for(i=first;i<doc.count && doc.lines[i].runnable && doc.lines[i].runid==runid;i++){
  if(i>first)text[used++]='\n';
  n=strlen(doc.lines[i].text);memcpy(text+used,doc.lines[i].text,n);used+=n;
 }
 fd=open("/dev/snarf",OWRITE|OTRUNC);
 if(fd<0)strcpy(feedback,"Cannot open snarf");
 else{n=write(fd,text,used);close(fd);strcpy(feedback,n==used?"Snarfed rc block":"Snarf failed");}
 free(text);paintstatus();
}

/* The private viewer pipe distinguishes a deliberate button click from text
 * submitted by a model or typed into the composer. */
static void
sendrun(int first, int graphical)
{
	uchar *packet;char command[MaxGuestCommand+1];int i,n,used,frame,wrote,runid;
	if(sending || view.pending){strecpy(feedback,feedback+sizeof feedback,"Wait for the current operation before running this block");paintstatus();return;}
	used=0;runid=first<doc.count?doc.lines[first].runid:0;
	for(i=first;i<doc.count && doc.lines[i].runnable && doc.lines[i].runid==runid;i++){
		n=strlen(doc.lines[i].text);
		if(used+n+(i+1<doc.count && doc.lines[i+1].runnable && doc.lines[i+1].runid==runid?1:0)>MaxGuestCommand){strecpy(feedback,feedback+sizeof feedback,"Command exceeds the guest runtime's 384-byte limit");paintstatus();return;}
		memcpy(command+used,doc.lines[i].text,n);used+=n;
		if(i+1<doc.count && doc.lines[i+1].runnable && doc.lines[i+1].runid==runid)command[used++]='\n';
	}
	command[used]=0;
	if(used==0){strecpy(feedback,feedback+sizeof feedback,"Empty rc block cannot run");paintstatus();return;}
	frame=used+1;packet=malloc(frame+4);if(packet==nil)return;
	packet[0]=0x80;packet[1]=0;packet[2]=frame>>8;packet[3]=frame;packet[4]=graphical?'W':'C';memcpy(packet+5,command,used);
	wrote=inputfd<0?-1:write(inputfd,packet,frame+4);
	if(wrote!=frame+4){if(inputfd>=0)close(inputfd);inputfd=-1;guestaction=0;strecpy(feedback,feedback+sizeof feedback,"Guest action dispatch failed; no automatic retry");}
	else{guestaction=1;sending=1;expected=view.sequence+1;started=nsec();strcpy(working,"Working.");strecpy(feedback,feedback+sizeof feedback,"Running clicked rc block in selected 9front workspace");}
	free(packet);paintstatus();
}

static void
cancel(void)
{
 char file[512];
 int fd;
 if(!view.pending) return;
	if(guestaction){viewabandon(&view);strecpy(feedback,feedback+sizeof feedback,"Wait hidden; job may continue; chat input waits");paintstatus();return;}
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
	emojifree();
 exits(nil);
}

static MdDoc history;
static void
toggleraw(void)
{
 selection=selecting=0;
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

static int
isbackendreset(char *question, char *notice)
{
	int i,n;
	if(question==nil || notice==nil || strstr(notice,"reset the conversation before switching backend")==nil ||
	   strncmp(question,"/backend ",9)!=0)
		return 0;
	n=strlen(question+9);
	if(n<1 || n>32 || question[9]<'a' || question[9]>'z')return 0;
	for(i=0;i<n;i++){
		char c=question[9+i];
		if(!((c>='a'&&c<='z') || (c>='0'&&c<='9') || c=='_' || c=='-'))return 0;
	}
	memcpy(backendtarget,question+9,n);backendtarget[n]=0;
	return 1;
}

static void
backendcancel(void)
{
	backendmodal=0;
	appendtext("Backend switch cancelled; selected backend and model history are unchanged.",1,MdNotice);
	layout();paint();
}

static void
backendconfirm(void)
{
	char command[48];
	uchar packet[128];
	int n1,n2,n,wrote;
	backendmodal=0;
	snprint(command,sizeof command,"/backend %s",backendtarget);
	n1=strlen("/reset");n2=strlen(command);
	packet[0]=packet[1]=packet[2]=0;packet[3]=n1;memcpy(packet+4,"/reset",n1);
	n=4+n1;packet[n]=packet[n+1]=packet[n+2]=0;packet[n+3]=n2;memcpy(packet+n+4,command,n2);n+=4+n2;
	wrote=inputfd<0?-1:write(inputfd,packet,n);
	if(wrote!=n){
		strecpy(feedback,feedback+sizeof feedback,"Switch dispatch uncertain; inspect /backend before retrying");
		appendtext("Backend switch dispatch was incomplete or unknown; inspect the selected backend before retrying.",1,MdNotice);
		layout();paint();return;
	}
	appendtext("Confirmed: clearing model history and switching backend.",1,MdNotice);
	sending=1;expected=view.sequence+2;strcpy(working,"Working.");started=nsec();
	strecpy(feedback,feedback+sizeof feedback,"Resetting context and switching backend");
	paint();
}

static void
actions(Mouse *mouse)
{
	static char *items[]={"send", "paste", "snarf", "copy latest raw", "toggle latest raw", "abandon result", "pan code left", "pan code right", "emoji credits", "quit chat", nil};
 static Menu menu={items};
 switch(emenuhit(2,mouse,&menu)){
 case 0:sendinput();break;
 case 1:pasteinput();break;
	case 2:copyselection();break;
	case 3:copyraw();break;
	case 4:toggleraw();break;
	case 5:cancel();break;
	case 6:horizontal-=8;if(horizontal<0)horizontal=0;break;
	case 7:horizontal+=8;break;
	case 8:strecpy(feedback,feedback+sizeof feedback,"OpenMoji CC BY-SA; Noto Emoji OFL 1.1");break;
	case 9:quitchat();break;
 }
}

void
responseviewer(char *dir, char *root, char *id, int ready, int parent, int input)
{
 Event e;
 ulong timer,kind;
 int page, opened;
 char *spec;
 inputfd=input;directory=dir;mountroot=root;conversation=id;parentpid=parent;loaded=-1;viewinit(&view);refreshmodel();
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
	emojiinit(root,id,1);
 mascotinit(root);
 ink=display->black;
 blue=allocimage(display,Rect(0,0,1,1),screen->chan,1,0x174b80ff);
 muted=allocimage(display,Rect(0,0,1,1),screen->chan,1,0x555555ff);
 shade=allocimage(display,Rect(0,0,1,1),screen->chan,1,0xeeeeeeff);
 noticebg=allocimage(display,Rect(0,0,1,1),screen->chan,1,0xfff0c0ff);
 selectbg=allocimage(display,Rect(0,0,1,1),screen->chan,1,0x8ab6e6ff);
 if(!blue || !muted || !shade || !noticebg || !selectbg) sysfatal("Gerard colors: %r");
 lh=fixed->height+3;
	if(emojifont!=nil && emojifont->height+3>lh)lh=emojifont->height+3;
 einit(Emouse|Ekeyboard);timer=etimer(0,450);
 write(ready,"1",1);close(ready);
 paint();
 for(;;){
  kind=event(&e);
  page=Dy(body)/lh-1; if(page<1) page=1;
  if(kind==timer){refresh();continue;}
  if(backendmodal){
   if(kind==Ekeyboard){
    if(e.kbdc=='\n' || e.kbdc=='y' || e.kbdc=='Y')backendconfirm();
    else if(e.kbdc==0x1b || e.kbdc=='n' || e.kbdc=='N')backendcancel();
   }else if(kind==Emouse){
    if((e.mouse.buttons&1) && !(previousbuttons&1)){
     if(ptinrect(e.mouse.xy,backendyes))backendconfirm();
     else if(ptinrect(e.mouse.xy,backendno))backendcancel();
    }
    previousbuttons=e.mouse.buttons;
   }
   continue;
  }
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
   if((e.mouse.buttons&1) && !(previousbuttons&1)){
    if(ptinrect(e.mouse.xy,body)){
     int ri,yy;Rectangle b;Row *r;
     ri=top+(e.mouse.xy.y-body.min.y)/lh;
     if(ri>=0 && ri<nrows && rows[ri].line<0){
      yy=body.min.y+(ri-top)*lh;
      r=&rows[ri];
      b=Rect(body.max.x-116,yy+1,body.max.x-62,yy+lh-1);
      if(ptinrect(e.mouse.xy,b))snarfblock(r->begin);
      else{b=Rect(body.max.x-56,yy+1,body.max.x-4,yy+lh-1);if(ptinrect(e.mouse.xy,b))sendrun(r->begin,1);}
     }else selectpoint(e.mouse.xy,1);
    }
   }else if((e.mouse.buttons&1) && selecting){
    Point q;q=e.mouse.xy;
    if(q.y<body.min.y){if(top>0)top--;q.y=body.min.y;}
    else if(q.y>=body.max.y){if(top<nrows-1)top++;q.y=body.max.y-1;}
    selectpoint(q,0);
   }
   if(!(e.mouse.buttons&1) && (previousbuttons&1))selecting=0;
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
static char *settingnames[]={"network","audio","plumbing","vision","sources"};
static char *settinglabels[]={"Guest networking","Audio I/O and mixer","Shared plumbing","Visual input","Plan 9 sources (read-only)"};
static char *settingicons[]={"1F310","1F50A","1F517","1F441","1F4DA"};
static int settingon[5], settingoriginal[5], settingoptional[5], settingstartup;
static char settingpolicy[5][32], settingbackend[64], settingdeadline[64], settingerror[192];
static Rectangle settingrows[5], settingapply;

/* Draw the settings symbols with the same bundled emoji assets as chat text.
 * Keep the full textual choice beside each icon, including when the bundle is
 * unavailable, so the selector remains understandable without artwork. */
static int
settingicon(int i, Point p)
{
	Emoji *e;
	Image *mask;
	Rune glyph[2];

	if(emojidb == nil)
		return 0;
	e = emojifind(emojidb, settingicons[i]);
	if(e == nil)
		return 0;
	if(emojifont != nil && e->glyph != 0){
		glyph[0] = e->glyph;
		glyph[1] = 0;
		runestring(screen, p, display->black, ZP, emojifont, glyph);
	}else if((mask = emojiimage(e)) != nil)
		draw(screen, Rect(p.x, p.y, p.x+EmojiPixels, p.y+EmojiPixels), display->black, mask, mask->r.min);
	else
		return 0;
	return EmojiPixels+6;
}

static void
settingspaint(void)
{
 int i,y,x;char text[256];
 draw(screen,screen->r,display->white,nil,ZP);
 string(screen,addpt(screen->r.min,Pt(12,10)),display->black,ZP,font,settingstartup?"Gerard — new workspace settings":"Gerard — current workspace settings");
 for(i=0;i<5;i++){
  y=screen->r.min.y+48+i*36;
  settingrows[i]=Rect(screen->r.min.x+10,y,screen->r.max.x-10,y+30);
  snprint(text,sizeof text,"[%s] %s: %s%s",settingon[i]?"x":" ",settinglabels[i],settingpolicy[i],settingstartup&&settingoptional[i]?"":" (fixed)");
  x=settingicon(i,Pt(settingrows[i].min.x+4,y+7));
  string(screen,Pt(settingrows[i].min.x+4+x,y+5),display->black,ZP,font,text);
 }
 snprint(text,sizeof text,"Backend: %s",settingbackend);string(screen,addpt(screen->r.min,Pt(14,238)),display->black,ZP,font,text);
 snprint(text,sizeof text,"Task deadline: %s (host setting)",settingdeadline);string(screen,addpt(screen->r.min,Pt(14,262)),display->black,ZP,font,text);
 if(settingerror[0])string(screen,addpt(screen->r.min,Pt(14,286)),display->black,ZP,font,settingerror);
 settingapply=Rect(screen->r.min.x+12,screen->r.min.y+320,screen->r.max.x-12,screen->r.min.y+352);
 draw(screen,settingapply,display->black,nil,ZP);
 string(screen,addpt(settingapply.min,Pt(8,6)),display->white,ZP,font,settingstartup?"Start workspace":"Close");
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
 int p[2],pid,i,fd,n,wrote,oldbuttons,apply,cancel;char result,buf[32768],file[512],ioerror[ERRMAX],*value;
 Event e;
 if(pipe(p)<0)return -1;
 pid=rfork(RFPROC|RFFDG|RFNAMEG|RFNOTEG|RFNOWAIT);
 if(pid!=0){
  close(p[1]);if(pid<0){close(p[0]);return -1;}
  alarm(0);n=read(p[0],&result,1);close(p[0]);
  return n==1 && result=='1'?1:n==1 && result=='E'?-1:0;
 }
 close(p[0]);alarm(0);notify(settingsnote);settingsactive=1;settingstartup=startup;
 for(i=0;i<5;i++){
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
 if(newwindow("-dx 620 -dy 396")<0 || initdraw(nil,nil,"Gerard — settings")<0){write(p[1],"E",1);close(p[1]);exits("settings draw");}
 emojiinit(root,id,!startup);
 einit(Emouse|Ekeyboard);oldbuttons=0;settingspaint();
 for(;;){
  n=event(&e);apply=cancel=0;
  if(n==Ekeyboard){
   if(e.kbdc=='\n' && !settingerror[0])apply=1;
   if(e.kbdc==0x1b)cancel=1;
   if(startup && (i=e.kbdc=='n'?0:e.kbdc=='a'?1:e.kbdc=='p'?2:e.kbdc=='v'?3:e.kbdc=='s'?4:-1)>=0 && settingoptional[i])settingon[i]=!settingon[i];
  }else if(n==Emouse){
   if((e.mouse.buttons&1) && !(oldbuttons&1)){
    for(i=0;i<5;i++)if(startup && settingoptional[i] && ptinrect(e.mouse.xy,settingrows[i]))settingon[i]=!settingon[i];
    if(ptinrect(e.mouse.xy,settingapply) && !settingerror[0])apply=1;
   }
   oldbuttons=e.mouse.buttons;
  }
  if(cancel || apply){
   result=apply?'1':'0';
   if(apply && startup)for(i=0;i<5;i++)if(settingoptional[i] && settingon[i]!=settingoriginal[i]){
    snprint(file,sizeof file,"%s/%s/%s",root,id,settingnames[i]);
    alarm(5000);fd=open(file,OWRITE);value=settingon[i]?"on":"off";
    wrote=fd<0?-1:write(fd,value,strlen(value));
    if(wrote!=(int)strlen(value)){
     rerrstr(ioerror,sizeof ioerror);
     if(wrote<0)snprint(settingerror,sizeof settingerror,"%s write failed/unknown: %.80s. Esc cancels; do not retry.",settinglabels[i],ioerror);
     else snprint(settingerror,sizeof settingerror,"%s short write %d/%d; outcome unknown. Esc cancels; do not retry.",settinglabels[i],wrote,(int)strlen(value));
     result='0';
    }
    if(fd>=0)close(fd);alarm(0);
    if(result=='0')break; /* unknown write is not retried; discard this conversation */
   }
   if(result=='0' && apply){
    if(!settingerror[0])strcpy(settingerror,"Setting write failed/unknown; Esc cancels; do not retry.");
    settingspaint();continue;
   }
   write(p[1],&result,1);close(p[1]);
   fd=open("/dev/wctl",OWRITE);if(fd>=0){write(fd,"delete",6);close(fd);}
   exits(nil);
  }
  settingspaint();
 }
}
