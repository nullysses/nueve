#include <u.h>
#include <libc.h>
#include <bio.h>
#include "emoji.h"

Emojidb*
emojiopen(char *root)
{
	Biobuf *b;
	Emojidb *db;
	Emoji *e, *p;
	char *path, *line, *f[6];
	int n;
	Rune first;

	path = smprint("%s/catalog.tsv", root);
	if(path == nil)
		return nil;
	b = Bopen(path, OREAD);
	free(path);
	if(b == nil)
		return nil;
	db = mallocz(sizeof *db, 1);
	if(db == nil){
		Bterm(b);
		return nil;
	}
	db->starts = mallocz((0x110000+7)/8, 1);
	if(db->starts == nil){Bterm(b);emojiclose(db);return nil;}
	while((line = Brdstr(b, '\n', 1)) != nil){
		n = getfields(line, f, nelem(f), 0, "\t");
		if(n != 6){
			free(line);
			werrstr("invalid emoji catalog row");
			goto Err;
		}
		p = realloc(db->items, (db->n+1)*sizeof *p);
		if(p == nil){
			free(line);
			goto Err;
		}
		db->items = p;
		e = &db->items[db->n++];
		e->storage = line;
		e->key = f[0]; e->utf8 = f[1]; e->name = f[2]; e->icon = f[3];
		e->glyph = strcmp(f[4], "-") == 0 ? 0 : strtoul(f[4], nil, 16);
		e->qualification = f[5];
		chartorune(&first,e->utf8);
		if(first>=0 && first<=0x10FFFF)
			db->starts[first>>3] |= 1<<(first&7);
	}
	Bterm(b);
	return db;
Err:
	Bterm(b);
	emojiclose(db);
	return nil;
}

void
emojiclose(Emojidb *db)
{
	int i;
	if(db == nil)
		return;
	for(i=0; i<db->n; i++)
		free(db->items[i].storage);
	free(db->items);
	free(db->starts);
	free(db);
}

Emoji*
emojifind(Emojidb *db, char *query)
{
	Emoji *e, *name;
	int i;
	name = nil;
	for(i=0; i<db->n; i++){
		e = &db->items[i];
		if(strcmp(query, e->key)==0 || strcmp(query, e->utf8)==0)
			return e;
		if(strcmp(query, e->name)==0){
			if(strcmp(e->qualification, "fully-qualified")==0)
				name = e;
			else if(name == nil)
				name = e;
		}
	}
	return name;
}

Emoji*
emojimatch(Emojidb *db, char *s, int *nbytes)
{
	Emoji *best, *e;
	int i, n, len, available;
	Rune r, first;
	best = nil; len = 0; available = strlen(s);
	chartorune(&first,s);
	if(first<0 || first>0x10FFFF || db->starts==nil || !(db->starts[first>>3] & (1<<(first&7)))){
		*nbytes=0;
		return nil;
	}
	for(i=0; i<db->n; i++){
		e = &db->items[i]; n = strlen(e->utf8);
		if(n > len && n <= available && memcmp(s, e->utf8, n)==0){
			best = e; len = n;
		}
	}
	if(best != nil && s[len] != 0){
		chartorune(&r, s+len);
		chartorune(&first, s);
		/* Do not silently turn an unsupported cluster into a supported prefix. */
		if(r==0x200D || r==0xFE0E || r==0xFE0F || r==0x20E3 ||
		   (r>=0x1F3FB && r<=0x1F3FF) || (r>=0xE0020 && r<=0xE007F) ||
		   (first>=0x1F1E6 && first<=0x1F1FF && r>=0x1F1E6 && r<=0x1F1FF)){
			best = nil; len = 0;
		}
	}
	*nbytes = len;
	return best;
}

char*
emojiiconpath(char *root, Emoji *e, int size, int depth)
{
	int n;
	if(e == nil || strcmp(e->icon, "-")==0 || (size!=16 && size!=24 && size!=48) || (depth!=1 && depth!=8)){
		werrstr("emoji icon or requested size/depth unavailable");
		return nil;
	}
	n=strlen(e->icon);
	if(n<1 || n>128 || strspn(e->icon,"0123456789ABCDEF-")!=n){
		werrstr("invalid emoji asset identifier");
		return nil;
	}
	return smprint("%s/icons/%d/k%d/%s.img", root, size, depth, e->icon);
}
