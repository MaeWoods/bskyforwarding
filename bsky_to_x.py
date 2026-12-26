"""Open Bluesky posts and threads in X's compose window.
"""
import json
import sys
import re
import subprocess
import unicodedata
from urllib.parse import quote, urlencode
from urllib.request import urlopen
 
CAPTION = "[auto copied post from bluesky]"
API = "https://public.api.bsky.app/xrpc/app.bsky.feed."  # works for public posts
N_TO_FORWARD=5

def latest_threads(handle: str):
    """Addresses of the first post of your recent posts and threads"""
    params={"actor":handle,"filter":"posts_and_author_threads","limit":50}
    with urlopen(f"{API}getAuthorFeed?{urlencode(params)}", timeout=30) as response:
        feed = json.load(response)["feed"]
    roots = {}
    for item in feed:
        if item.get("reason"):  # repost or pin
            continue
        post = item["post"]
        reply = post["record"].get("reply")
        root = reply["root"]["uri"] if reply else post["uri"]
        if root.split("/")[2] == post["author"]["did"]:
            roots[root] = max(roots.get(root, ""), post["record"]["createdAt"])
    return sorted(roots, key=roots.get)


def thread_posts(root_uri):
    """The first post plus account's own replies, in time order."""
    params={"uri":root_uri,"depth":100}
    with urlopen(f"{API}getPostThread?{urlencode(params)}", timeout=30) as response:
        top = json.load(response)["thread"]
    if "post" not in top:  # deleted or blocked
        return []
    me = top["post"]["author"]["did"]
    found, queue = [], [top]
    while queue:
        node = queue.pop()
        found.append(node["post"])
        queue += [r for r in node.get("replies", [])
                  if "post" in r and r["post"]["author"]["did"] == me]
    return sorted(found, key=lambda p: p["record"]["createdAt"])


def clean(record):
    """Expand shortened links and remove @ from mentions."""
    raw = record.get("text", "").encode()
    # Positions are in bytes, so edit from the end backwards.
    for facet in sorted(record.get("facets", []),
                        key=lambda f: f["index"]["byteStart"], reverse=True):
        start, end = facet["index"]["byteStart"], facet["index"]["byteEnd"]
        for feature in facet["features"]:
            if feature["$type"].endswith("#link"):
                new = feature["uri"]
            elif feature["$type"].endswith("#mention"):
                # A Bluesky name may belong to someone else on X.
                new = raw[start:end].decode().lstrip("@").split(".")[0]
            else:
                continue
            raw = raw[:start] + new.encode() + raw[end:]
            break
    return unicodedata.normalize("NFC", raw.decode()).strip()


def length(text):
    """Roughly how X counts: links are 23, emoji and CJK are 2 each."""
    text = re.compile(r"https?://\S+").sub("x" * 23, text)
    return sum(1 if ord(c) <= 0x10FF or 0x2000 <= ord(c) <= 0x201F else 2 for c in text)


def split(text, limit=280):
    """Break long text between words so that nothing is cut off."""
    parts = []
    while length(text) > limit:
        cut = len(text)
        while length(text[:cut]) > limit:
            space = max(text.rfind(" ", 0, cut), text.rfind("\n", 0, cut))
            cut = space if space > 0 else cut - 1
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    return parts + [text]


def copy(text):
    subprocess.run(["pbcopy"], input=text.encode(), check=True,
                   env={"LC_CTYPE": "UTF-8"})


def open_compose(text):
    subprocess.run(["open", "https://x.com/intent/post?text=" + quote(text, safe="")],
                   check=True)


def share(posts):
    """Walk you through one post or thread."""
    parts = []
    for i, post in enumerate(posts):
        text = clean(post["record"])
        if i == 0:
            text = f"{CAPTION}\n\n{text}".strip()
        if post["record"].get("embed"):
            print("Note: a part has an image, video, quote or link card. Check it by hand.")
        if text:
            parts += split(text)
    if not parts:
        return
    open_compose(parts[0])
    for number, part in enumerate(parts[1:], start=2):
        input(f"Press Enter to copy part {number} of {len(parts)}...")
        copy(part)
        print("Copied. In X, click + to add to the thread, then paste (Cmd+V).")
    input("Press Enter once you have clicked Post...")


def main():
    print("Account user name: ", end="", flush=True)
    handle = sys.stdin.readline().strip()
    threads = [thread_posts(root) for root in latest_threads(handle)[::-1][:N_TO_FORWARD]]
    threads = [posts for posts in threads if posts]
    if not threads:
        print("No posts found.")
        return

    # Show each one in turn, newest first.
    for number, posts in enumerate(threads, start=1):
        thread = f", thread of {len(posts)}" if len(posts) > 1 else ""
        date = posts[0]["record"]["createdAt"][:10]
        print(f"\n--- {number} of {len(threads)} ({date}{thread}) ---")
        print("\n\n".join(clean(post["record"]) or "(no text)" for post in posts))

        answer = input("\n[Enter] open in X, [s]kip: ").strip().lower()
        while answer not in ("", "s"):
            answer = input("Press Enter to open or s to skip: ").strip().lower()
        if answer == "":
            share(posts)


if __name__ == "__main__":
    main()
