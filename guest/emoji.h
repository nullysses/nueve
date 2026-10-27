/* Gerard Emoji lookup API, MIT. Returned entries live until emojiclose. */
typedef struct Emoji Emoji;
typedef struct Emojidb Emojidb;
struct Emoji {
	char *key, *utf8, *name, *icon, *qualification;
	Rune glyph; /* private glyph ID for sequence.font, 0 if unavailable */
	char *storage;
};
struct Emojidb {
	Emoji *items;
	int n;
	uchar *starts; /* codepoint bitmap for a cheap non-emoji text fast path */
};
Emojidb *emojiopen(char *root);
void emojiclose(Emojidb *db);
Emoji *emojifind(Emojidb *db, char *query);
Emoji *emojimatch(Emojidb *db, char *text, int *nbytes);
char *emojiiconpath(char *root, Emoji *e, int size, int depth);
