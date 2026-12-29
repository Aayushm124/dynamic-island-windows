# Dynamic Island for Windows

A pill at the top-center of your screen, like the iPhone's Dynamic Island.

## Setup (one time)
1. Install Python 3.10+ from python.org (tick "Add Python to PATH").
2. Open a terminal in this folder and run:
       pip install -r requirements.txt
3. Start it:
       pythonw dynamic_island.py        (no console window)
       python dynamic_island.py --demo  (fake music, to try the UI)

## Using it
- Hover over the pill to expand it. Music controls work with Spotify, YouTube in
  Chrome/Edge, Windows Media Player, and other apps that show in Windows' volume flyout.
- Right-click the pill (or its tray icon) to choose "Start with Windows" or Quit.
- It always stays on top. If you'd like it to hide behind maximized or full-screen windows,
  turn that on in right-click > Theme > "Hide behind maximized windows" / "Hide during full-screen apps".

## Themes and looks  (right-click the island > Theme)
- Auto picks a theme by date and weather: snow in Dec-Jan or when it snows,
  diya + sparks around Diwali, colour clouds on Holi, rain when it's raining,
  stars late at night.
- Winter: snow falls, settles on the clock digits and piles up; hover shakes it off.
- Monsoon: rain and droplets on the glass; hover wipes them away.
- Diwali: a flickering diya, rising sparks and fireworks when a new song starts.
- Glow (Theme > Glow): style Beat pulse / Beat ripple (from the edges or the artwork) /
  Steady / Breathing / Rainbow / Edge sweep, beat sensitivity,
  colour Album / Theme / any colour you pick, Soft / Medium / Strong, and
  "Glow even when no music plays".
- Also in that menu: Glass style, Karaoke lyrics,
  Dim at night, Battery saver (calmer effects when unplugged).

## Video in island (YouTube)
Turn it on: right-click > Theme > "Video in island when I leave YouTube" (or Ctrl+Alt+Y).
While a YouTube video plays in Chrome/Edge, switch to another tab or app and the video
continues inside the island from the same second (the tab pauses). Switch back to the
YouTube tab and the video carries on there. In the island: ↩ jumps back to the tab,
✕ closes it. Some videos can't be played outside YouTube; the island will say so.

## Handy extras
- Timer / stopwatch: search "timer 5m", "10 min timer", "stopwatch"; type "stop" to cancel.
- Weather: shown next to the clock (set WEATHER_CITY at the top of the file to pick a city).
- Volume and brightness keys show a bar in the island.
- Downloads from Chrome/Edge/Firefox show progress; click "Download complete" to open the folder.
  Downloads somewhere other than your Downloads folder? Add it to DOWNLOAD_FOLDERS.
- Clipboard history: Ctrl+Alt+V. Enter pastes into the app you were using; Ctrl+Enter just copies.
  Kept in memory only, and items password managers mark as private are skipped.
- File shelf: drag files onto the island to park them, drag them out later.
  Click a file to open it, right-click to remove it, x clears the shelf.
- Calendar: right-click > Calendar… and paste your calendar's private iCal (.ics) link
  for "In 5 min" reminders and the next meeting in the hover view.

## Home and Music pages
Hover the island to open it. While a song plays it opens on **Music**.
- **Scroll up** over the island to slide to **Home**: clock, date, weather, battery, CPU and memory.
  A slim now-playing strip stays at the bottom, with pause and next; click the song name to go back.
- **Scroll down** to return to Music. The dots on the right edge show which page you're on; click them too.
- **Ctrl + scroll** over the island turns the volume up or down.
- Next time you hover, it opens on Music again. With nothing playing, it opens straight on Home.

## Circle to Search
Open the island's **Home** page and click the round search button next to the clock. The screen freezes:
scribble around anything (like on Android) or drag a box over it, then pick
- **Ask Gemini** - Gemini looks at what you circled and explains it in the island. Ask follow-ups there.
  (Needs your Gemini key: right-click > Gemini AI.) Enter does the same.
- **Google Lens** - opens Google Lens in your browser with what you circled: shopping, places, plants,
  homework, translations. The picture is also copied, so if Lens doesn't open you can paste it there.

Esc or right-click cancels. Nothing is saved: the picture only goes to Gemini or Google when you choose.

## Focus
Right-click the island > **Focus** and pick **25 min**, **50 min**, **Custom…** or **No timer**.
A small purple moon shows in the pill while you focus, and Momo puts on his glasses and reads.

- **Notifications wait.** WhatsApp and other app notifications don't pop up during focus. When it ends you
  get one summary ("3 notifications while you focused"); click it to see them all.
- **Bananas.** +1 for every 25 minutes you focus, with or without a timer. A session of 10 minutes or more
  always earns at least one.
- **With a timer**, a soft chime plays when it ends: "Focus done". Click it to start a 5-minute break.
- **Without a timer**, focus runs until you choose right-click > Focus > **End focus**. The menu also shows
  how long you've been going (or how long is left).

## Momo, your pet monkey
Momo leans on the right end of the island and reacts to what you're doing:
headphones and head-bobbing while music plays, glasses and a tiny book while a **timer** runs
(that's focus mode), snoozing late at night or when you're away, and a droopy face with an empty
bowl when it's hungry. It also dresses for the weather outside: a woolly cap at 18°C or colder, a scarf too
at 12°C, and a warm coat at 6°C. Its eyes follow your cursor. **Click** to pat it, **double-click** for a trick,
**hover** for its card (hunger, mood, bananas, streak, **Feed**, **Rename**).

**Earn bananas** by doing good things:
- focus, or finish a timer: +1 for every 25 minutes (at least 10 minutes)
- take your break: +1 if you step away for 3+ minutes within 10 minutes of finishing a timer
- tick off a reminder: +1
- open the island each day: +1, and +1 more every 3rd day of a streak
- listen together with a friend: +1 (twice a day)

Hunger drops slowly (a full Momo lasts about a day) and pauses while your PC is off. Momo never gets
sick and never nags. Right-click > **Pet** to feed, rename or hide it.

## Live cricket scores
While a team you follow is playing, its live score sits in the pill, e.g. `IND 148/1 (24)`.
Hover and scroll up to Home for the full line (`IND 148/1 (24) · need 164`); click it to open the match.
When the match ends, the result stays for 30 minutes (`IND won by 7 wkts`).
- Right-click > **Cricket** to tick your teams (India is on to start) or **Add another team…** by name.
- Scores update every minute during a match. Data: [SportScore](https://sportscore.com/) (free, no sign-up).

## Notifications from your apps
WhatsApp messages (and any app you switch on) show up in the island with a soft chime.
- Hover a notification to read all of it, then **Open**, **Dismiss** or **Mute for 1 hour**.
- The first time an app's notification arrives, the island offers to hide that app's Windows corner
  pop-up so it shows only in the island. Undo it any time: right-click > Notifications.
- Unread ones show as "2 new notifications" on the Home page; click it, or search `notifications`.
- Right-click > Notifications: choose apps, hide the message text, turn the sound off.
- How it works: Windows keeps your notifications in a list on your PC; the island reads that list.
  Nothing is sent anywhere.

## Camera and microphone dots
A green dot in the pill means an app is using your camera, an orange dot your microphone.
When the camera turns on, the island tells you which app. Hover and scroll up to Home to see
who's using what. Turn them off in right-click > Notifications.

## Reminders
Open search (Ctrl+Alt+Space) and type what you want, then press Enter:
- `remind me to call mom in 20 min`
- `remind me at 5pm to submit the assignment`
- `remind me tomorrow 9am gym` · `remind me tonight to call dad`
- `remind me on friday at 3pm to pay rent` · `reminder dec 20 7:30pm pack bags`

When it's time, the island beeps and shows the reminder. Click it when done; if you don't, it comes
back after 5 minutes (up to 3 times). If you're in a call or searching, it waits until you're free.
Type `reminders` to see them all; press Enter on one to delete it. Reminders survive restarts - one
that came due while your PC was off shows up when the island starts.

## Keyboard shortcuts (work from any app)
Change any of them: right-click the island > Shortcuts…
- Ctrl+Alt+I  show / hide the island
- Ctrl+Alt+O  keep it open (press again to let it close)
- Ctrl+Alt+G  ask Gemini
- Ctrl+Alt+R  mirror (camera)
- Ctrl+Alt+F  call or message a friend
- Ctrl+Alt+]  lyrics late? bring them sooner (each press = 0.25 s)
- Ctrl+Alt+[  lyrics early? delay them
  The timing you choose is remembered.
Clicking the tray icon also shows / hides it.

## Search
Press Ctrl+Alt+Space (or double-click the island) and start typing:
- apps: "chr" -> Google Chrome, "vsc" -> Visual Studio Code
- files and folders in Desktop, Documents, Downloads, Pictures, Music, Videos, OneDrive
- maths: 12*7+3, 2^10, 45 x 3  (Enter copies the answer)
- websites: youtube.com opens it, anything else searches Google
- songs: type "play kesariya", or while music is playing just type a song name.
  "Play" pauses the current song and plays the top YouTube result;
  "Find on Spotify" opens that search in Spotify. Lyrics switch automatically.
Up/Down to pick, Enter to open, Ctrl+Enter opens the file's folder, Esc to close.
Add more folders (like another drive) in EXTRA_SEARCH_FOLDERS at the top of the file.

## Video calls & messages (between Dynamic Island users)
Press Ctrl+Alt+F. The top row shows YOUR friend code (like K7Q-2MX) - press Enter to copy it and
send it to a friend. Add theirs with "Add a friend" (or just type their code in the box).
Then Ctrl+Alt+F > "Video call Riya" or "Message Riya". You can also just type their name in search.

- Incoming call: the island rings with their name - green to answer, red to decline.
- In a call: mute, camera off, bigger/smaller, hang up (buttons show when you move the mouse).
- Webcam: right-click > Calls & messages > Camera and pick it (also used by Mirror). In a call,
  the switch-camera button (shown when you have 2+ cameras) swaps live and is remembered.
- Messages pop up in the island; click one to reply.
- Calls go straight from laptop to laptop and are encrypted (WebRTC). If a network blocks direct
  connections, the free PeerJS relay carries the encrypted call. Your friend must have the island
  running to get calls and messages.
- Right-click > Calls & messages: add/remove friends, change your name, copy your code, or turn
  calls & messages off completely.

## Listen together
Play a song, press Ctrl+Alt+F and pick "Listen together with Riya". Riya's island asks her to join;
once she clicks, she hears the same song at the same moment:
- on her own Spotify, if she has Premium and connected Spotify in the island, or
- otherwise from YouTube, playing inside her island (with lyrics).
Play, pause, skip and seek stay in sync - and her island's buttons control the music for both of you.
The open island shows "with Riya". Stop: Ctrl+Alt+F > "Stop listening with Riya".

## Send files to friends
Ctrl+Alt+F > "Send a file to Riya" (or right-click a file on the shelf > Send to a friend).
Riya's island asks her to accept; the file goes laptop to laptop (up to 500 MB) into
Downloads\Dynamic Island and onto her file shelf. Only people in your friends list can send you files.

## Winter snowplow
In the winter theme, snow slowly piles up along the bottom of the island. When it gets deep, a
little snowplow (blinking light and all) drives in from one end, pushes the snow off and leaves
through the other end. Hovering the island still shakes the snow off too.

## Earbuds battery
Connect your Bluetooth earbuds/headphones: the island shows their name and battery %
(green / orange / red). It warns you at 20% and 10%, and says when they disconnect.
Type "earbuds" or "battery" in search any time to see the level.
The % is the same one Windows shows in Settings > Bluetooth & devices; if Windows doesn't
show a % for your earbuds, the island can't either (it still shows connect / disconnect).

## Mirror
Ctrl+Alt+R (or search "mirror", or right-click > Mirror) turns the island into a mirror,
so you can check how you look before a video call. The camera is only on while it's open
("Camera on" shows in the corner). Close with the X or Ctrl+Alt+R; it also turns off by
itself after 3 minutes.

## Gemini AI
One-time setup: right-click the island > Gemini AI > Connect Gemini… > "Get a free key".
Sign in with Google, click Create API key, copy it, paste it, Connect. The key stays on your PC.

Ask: press Ctrl+Alt+G, or type a question in search (Ctrl+Alt+Space) and pick "Ask Gemini".
Start with "?" to skip the normal search results. The answer appears inside the island.
Type again to ask a follow-up, scroll for long answers, Copy, New chat, or Esc to close.

It knows what's going on, so you don't have to explain:
- "what does this song mean?" / "translate this line": it gets the song, the artist and its lyrics.
- "summarise what I copied" / "reply to this politely": it reads your clipboard.
- "what do I have tomorrow?": it reads your calendar (if you connected one).

Translate lyrics: right-click > Gemini AI > Translate lyrics:
- Show translation under the lyrics: the open island shows the meaning under each line.
- Show translation instead of the lyrics: the small pill sings in the translated language.
- Into English or Into Hindi. Each song is translated once and remembered.

Speed: right-click > Gemini AI > "Fast answers" (default, Flash-Lite, starts in about a second)
or "Smarter answers" (Flash, a bit slower, better for hard questions).

Free keys have a daily limit. If it's reached, the island says so; try again later.

## Spotify search inside the island (Premium)
One-time setup: right-click the island > Connect Spotify… and follow the steps
(create a free app at developer.spotify.com/dashboard with the Redirect URI
http://127.0.0.1:8888/callback, tick Web API, paste the Client ID, log in).
Then:
- Ctrl+Alt+P (or the magnifier next to the music controls) - type a song, Enter plays it
  in your Spotify app, Ctrl+Enter adds it to the queue.
- While music plays, Ctrl+Alt+Space also shows Spotify songs at the top.
If Spotify isn't open, the island opens it and starts the song.

## Moving it
Drag the island anywhere, even to another monitor. It remembers the spot.
Drag it near the top-center to snap it back, or right-click > Reset position.

## Jump to any part of the song
Hover the island, then click or drag the progress bar. Works for Spotify, YouTube in the browser
and most players. If Spotify ignores it, connect Spotify (right-click > Connect Spotify…) and
the island seeks through Spotify directly.

## Lyrics
While a song plays, the pill shows live synced lyrics from LRCLIB (free, needs internet).
If a song has no synced lyrics, you get the sound bars instead.
Works best with the Spotify app. If lyrics run early or late, change LYRICS_OFFSET.

## Customize
Edit the settings block at the top of dynamic_island.py: shortcuts, lyrics on/off, sizes, colours, the
24-hour clock, the bounce amount and how long alerts stay open.

## Make a standalone .exe
Double-click build_exe.bat. When it finishes, DynamicIsland.exe is in the dist folder.
Copy it anywhere (e.g. C:\DynamicIsland) and double-click to run - no Python needed.
Right-click the island > Start with Windows to launch it at startup.

## Updates and announcements
The island checks for a new version about once a day and shows "Update available" - click it to
download, install and restart. Right-click > "Check for updates" checks now (and shows your version).
Short announcements from the developer appear once each; turn them off with right-click >
"Announcements from the developer".

## Credits
Calls use PeerJS (peerjs.com, MIT licence), included as peerjs.min.js.
