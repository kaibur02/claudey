"""Small things he does for no reason, and toys he may think up. Words only: add freely."""

# (what the status line says, face, body movement or None)
HERE = [
    ("pottering about", "content", None),
    ("pottering about", "happy", None),
    ("having a big stretch", "happy", "cheer"),
    ("doing a little happy dance", "excited", "cheer"),
    ("pondering something very small", "thoughtful", "think"),
    ("trying to remember a dream", "sleepy", "think"),
    ("counting the floorboards", "curious", None),
    ("humming a tune of his own", "happy", None),
    ("practising a wink", "wink", None),
    ("listening very carefully to nothing", "curious", None),
]

# More to say on reaching a place, by station name. Rearranged rooms keep these names.
AT = {
    "window": ["watching for birds", "naming the clouds", "checking whether it might rain", "waiting for something to go past"],
    "shelf": ["looking for a book with a map in it", "putting the books in a new order, then back", "reading one page, very slowly"],
    "rug": ["following the pattern on the rug", "sitting in the exact middle of the rug", "lying down to see the ceiling"],
    "cushion": ["plumping the cushion first", "curled up for a little doze", "testing the cushion for comfiness"],
}

# (title, what to build). One at most every few hours, through the making-things helper.
TOYS = [
    ("Bubble Garden", "a screen of drifting bubbles to pop, each pop leaving a tiny flower behind"),
    ("Firefly Jar", "a night scene where tapping releases fireflies that gather in a glass jar"),
    ("Pocket Chimes", "a little set of wind chimes you can brush to play soft notes with WebAudio"),
    ("Sock Matcher", "a gentle memory game of matching pairs of patterned socks"),
    ("Tiny Weather", "a miniature island whose weather you change by tapping the sky"),
    ("Star Joiner", "a calm puzzle of joining stars into silly constellations that then get names"),
    ("Soup Maker", "a toy where you drop odd ingredients into a pot and read what soup you made"),
    ("Paper Boats", "steer a paper boat down a winding stream, collecting leaves"),
    ("Snail Race", "pick a snail and cheer it on in a very slow race"),
    ("Mossy Orbit", "a small 3D planet you can spin and plant trees on"),
]
