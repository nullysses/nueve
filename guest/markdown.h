/* Display-only Markdown. The caller's original bytes are never changed. */
typedef struct MdLine MdLine;
typedef struct MdDoc MdDoc;
enum { MdText, MdHeading, MdList, MdCode, MdPre, MdNotice };
enum { MdPlain=0, MdBold=1, MdItalic=2, MdMono=4, MdLink=8 };
struct MdLine {
 char *text;
 unsigned char *style;
 int kind;
 int runnable;
 int runid;
};
struct MdDoc {
 MdLine *lines;
 int count;
};
int mdparse(const char*, MdDoc*, int);
void mdfree(MdDoc*);

int mdappend(MdDoc*, const char*, int, int);
