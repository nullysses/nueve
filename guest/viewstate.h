/* Local display state only; never part of the agent/executor protocol. */
typedef struct ViewState ViewState;
struct ViewState { int sequence, phase, pending; char state[16]; };
void viewinit(ViewState*);
int viewupdate(ViewState*, const char*);
const char *viewtick(ViewState*);
void viewabandon(ViewState*);
