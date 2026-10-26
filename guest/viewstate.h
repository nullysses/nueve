/* Local display state only; never part of the agent/executor protocol. */
typedef struct ViewState ViewState;
struct ViewState { int sequence, phase, pending; char state[16]; };
void viewinit(ViewState*);
int viewupdate(ViewState*, const char*);
const char *viewtick(ViewState*);
void viewabandon(ViewState*);
/* Byte cursors always stop on UTF-8 boundaries. Insertion is all-or-nothing. */
int viewinsert(char*, int, int*, const char*);
void viewedit(char*, int*, int);
int viewchoice(const char*, char*, int*);
