# BFME2 Map Forge - user guide

Map Forge makes complete, installable skirmish maps for **The Battle for Middle-earth II**.
You pick a place in Middle-earth, set as much or as little as you like, and press
**Forge map**; usually 10 to 30 seconds later you have a map to look over, rename, install
and play - alone, against the AI, or online with friends.

Every setting in the app has a small **?** beside its name: click it for a one- or
two-sentence reminder of what it does. This guide is the long version.

The app has three rooms, chosen at the top of the window:

- **War Table** - choose the place in Middle-earth and set up the map, then **Forge map**.
- **Forged Maps** - look over the maps you forged (or any other map on your PC), change them in
  the map editor, and install or export them.
- **Map Library** - every map you have: the ones in the game and the ones stored away, sorted
  into groups.

- [Starting the app](#starting-the-app)
- [1. Choose the land](#1-choose-the-land)
- [2. Shape the map](#2-shape-the-map)
  - [Players and teams](#players-and-teams) - [Terrain](#terrain-tab) - [Water & Sea](#water--sea-tab) - [World & Sky](#world--sky-tab) - [Symmetry & Feel](#symmetry--feel-tab) - [Objectives & Seed](#objectives--seed-tab)
- [The symmetry dials](#the-symmetry-dials)
- [Water](#water)
- [3. The result](#3-the-result)
- [4. Edit the map](#4-edit-the-map)
- [Installing and playing](#installing-and-playing)
- [Playing online with friends](#playing-online-with-friends)
- [Map Library](#map-library)
- [Updates](#updates)
- [Settings](#settings)
- [Troubleshooting](#troubleshooting)

---

## Starting the app

Run **BFME2 Map Forge** from the Start menu (or `BFME2MapForge.exe`). It opens
in its own window - no browser and no console. **F11** toggles full screen; closing the
window stops the app.

The first time, it finds your BFME2 install and reads the game's own data (textures,
trees, buildings, creatures) - about a minute. If it can't find the game, it asks for the
folder (the one containing `lotrbfme2.exe`). No game files are copied or shipped: the app
reads your install.

If something goes wrong with no window to show it, look in
`%LOCALAPPDATA%\BFME2MapCompanion\companion.log`.

---

## 1. Choose the land

The map takes its look and life from a place on the map of Middle-earth: the ground
textures, trees and shrubs, how rough the land is, how much water there is, the
creatures in the lairs, the hamlets and ruins, the weather and ambient sounds, and the
language of its name.

The ground is painted the way the official maps paint it: each kind of ground - grass,
lush grass, leaf litter, dirt, rock, shore - is several textures that EA's designers lay
side by side, in natural patches (16-21 textures a map). The land itself adds its own
look on top of the region's: a marsh (low, wet ground among pools and channels) gets
Dead Marshes mud and grass, reeds and ferns, dead trees and dark rocks, and frogs in the
reeds, wherever it lies. Round each fortress the ground is dressed as on the official maps
- grass and shrubs from close by, trees and rocks a little further out - leaving the
fortress and the AI's first buildings their room.

Every kind of ground has its own things in it, as on the official and the best community maps: rocks
gathered at the foot of cliffs and along the banks, ducks and egrets on the shores, deer, elk and wolves in
the woods, dead trees on the plains (old bones too, in the dark lands), smoke on Mordor's heights, spruces and snowy rocks in the north, rock clumps and
molten rock in Mordor. Anything with snow on it (a snow-capped spruce, rock, ruin or lair) stands on or beside
snow; where the ground has none it is the same thing without the snow. Boulders under a cliff are of the cliff's own
stone, dark or pale. A wood's trees are about one size -
a little smaller along its edge, older woods taller than young ones - not big and small mixed at random - and its kinds grow in patches: a stretch of
edge is lighter pioneer trees, the next the wood's own, rather than every kind mixed tree by tree. Each map draws its own
few kinds of wood, shrubs and rocks from its region's: one map of Gondor grows dark oaks, the next cypress or southern
broadleaves. A cliff
face is several of the region's rock and cliff textures in patches, matched in colour, not one strip repeated
round every face - and now and then a seam of another colour runs through a map's cliffs, like a vein of ore. Grass and shrubs stop at the
shallows (reeds and marsh plants stand in them). A long ruin or a slab of rubble on uneven ground is sunk until
its low side meets the ground, as on the official maps, so no end hangs in the air; where that would bury it,
it goes elsewhere. Rocks too: once everything is placed, each rock is settled into the slope it lies on (a boulder
on a hillside half sunk into it), turned or moved a few paces onto a ledge or the foot of a cliff where it has no
seat as it lies, and taken away only where it can't sit anywhere near (a flat slab can't stand on a cliff face). And scenes are set down whole where such a thing would be - a farmstead's fences, hay
and livestock by a hamlet, a dock with its boats and nets where a hamlet meets the water, an orc camp out in
the wilds, a battlefield's barricades and fallen beside a road between the sides, ruins under a cliff -
each taken as a map-maker composed it, from the region's own kind (Shire farmsteads in the Shire, Lake-town
docks by the Long Lake, orc camps in Mordor). A famous place (the Green Dragon, Farmer Maggot's farm) never comes with a scene; Maggot's and
Longbottom's farms stand, very rarely, as landmarks. The Settlements and Ruins sliders set how many. A scene
never brings along the pieces a map-maker built the land itself from (whole mountains, cliff faces, great
gates, a few models that draw broken), so it can't leave a block of rock standing on open grass. A dwarf scene with great walls or columns stands only at the foot of a mountainside or crag, where such halls are cut; and no scene brings an outpost or signal fire of its own - capturable buildings come only from the sites you set.

The **Middle-earth location** panel on the War Table shows the game's own War of the Ring board, read
from your BFME2 install (if the game can't be read, a simple drawn map of the regions stands in for it).
Its expand button opens the board large, to zoom (wheel) and pan (right-drag) while you pick.
*Spot* or *Area* chooses which of the first two below you're doing.

- **Pick a spot** - click one point. The map is drawn from there.
- **Draw an area** - click the corners of a shape and close it (**Close** or Enter; **Undo** or
  Backspace takes back a corner); the map is drawn from a random point inside it (so each Forge can
  differ). **Reset** goes back to a random spot.
- **Random spot** (or the **R** key) - lets the map choose where, and keeps it a surprise:
  the map just says *Random*, and each Forge draws a spot (a different one for every map
  of a run of variations). Mostly it lands in a region - every region has the same chance,
  big or small, and the spot can be anywhere within it, near a neighbour now and then for a mix.
  Sometimes it falls on the borderland between two regions, now and then anywhere at all,
  and the wilds between the realms come up as often as any one region. The result's *Origin* view shows where it came from. Click the
  map or a region to choose a spot yourself again.
- **Quick pick** - jump straight to a region's heart (Rohan, Mordor, Mirkwood...).

Under the map, **This spot is** shows the mix of regions at that point - near a border
you get a blend (Rohan with a touch of Fangorn, say), and the map blends too. Far from any
region is "the wilds", neutral country.

---

## 2. Shape the map

Everything defaults to **Auto**, which lets the region decide. Change only what you care
about. The settings sit on the War Table's **Map Sculptor** panel: players and teams at the top, the
rest on five tabs (a dot on a tab means something on it is set away from Auto). **Recipes** (1v1 duel,
2v2 teams, Lake & ports, Moria delving...) set several things at once; each starts the landscape from
scratch, while players and symmetry stay as they are unless the recipe sets them. **Randomize world**
rolls the landscape, symmetry, weather and spot at random and keeps your players and teams; **Roll
terrain** and **Roll world** do the same for just their tab, and **All Auto** puts that tab back.
**Reset all** puts every setting back to Auto.

Beside the settings, the **Live map blueprint** sketches what you've asked for - the landform, land and
sea, where the bases stand, the woods, hamlets and lairs - and the **Forge summary** lists it in
words. The blueprint is a sketch to show the settings at a glance, not the map: the real map is only
made when you forge it.

### Your own recipes

Found settings you like? Under the ready-made recipes, type a name in the **Recipe name** box
(up to 40 characters) and save it. A recipe keeps every setting on the tabs - players and teams, the four
symmetry dials and Look, every Land and World choice, forests, settlements, ruins, farm
sites, lair and site counts, camera height. It does *not* keep the spot or the seed: a
preset is a recipe, not a place. Saving under a name you already have asks before
replacing it.

Your recipes appear as chips under **Saved**. Click one to load it: every
setting is put back exactly, while the spot you picked and any seed you typed stay as
they are, so you can try one recipe across many places. The small **×** on a chip deletes
it (after asking). You can keep up to 100.

**Last forge** comes first in the preset row, before the ready-made presets: every time you
forge, its settings are kept under that name automatically, so you can always go back to
them. Like your own presets it puts the settings back and leaves the spot and seed alone; it
isn't one of your 100.

They live in `presets.json` in the app's settings folder -
`%LOCALAPPDATA%\BFME2MapCompanion\presets.json` for the installed app
(`%USERPROFILE%\.bfme2-companion\presets.json` when run from source) - so they survive
updates; copy that file to take them to another PC.

### Players and teams

At the top of the Map Sculptor, above the tabs.

| Setting | What it does |
|---|---|
| **Players** | 2 to 8. The map's size, the number of lairs and sites, and the farm rings all follow it. |
| **Layout** | *Free-for-all*, or *Teams* (allies start side by side). |
| **Team sizes** | Players per team, comma separated: `2,2`, `3,3`, `2,2,2`, `4,4`, `3,1`... The chips offer the even splits, one player against the rest, and the common games of a few people against more computer players (`3,2`, `4,2`, `5,2`, `4,3`, `5,3`) and three uneven sides (`3,2,2`, `3,3,2`); type any other split that adds up. Teams of equal size can have mirrored land; uneven teams (`3,5`) can't - they get a *defensible pocket* instead (below). |
| **Help for the smaller side** | Uneven teams only (`3,5`, `2,2,3`...): the side with fewer players - usually the people, against more computer players - may hold less land, so it can be given help instead. *Some*: every base of the smaller side gets an Outpost on its own ground. *Lots*: two Outposts each, and a ruined tower beside each pass into their pocket, for them to garrison against whoever comes through. If the ground has no room for one, the result says so. *Auto* and *None*: no extra help. |

### Terrain tab

| Setting | What it does |
|---|---|
| **Landform** | The map's one big shape. *Open country*; *Central hill*; *Plateau* (a raised table with a cliff rim); *Crater* (a ring wall breached towards every base); *Basin & lake*; *Ridges & passes*; *Vales* (each base in its own valley); *High ground* (each base on a rise, valleys between); *Canyon* (gorges winding along the borders between the bases); *Terraces*; *Badlands* (gullies and rock spires); *Drumlin hills* (swarms of low, long hills over part of the land); *Dunes*. *Auto* picks one that suits the region - dunes in Harad, ridges in the mountains. Whatever the landform, most maps stand on two to four levels - broad tiers joined by a soft rise, a steep bank or a cliff line broken by ramps, with long ramps where the roads climb - and each base stands on its own level ground at its own height. See *What shapes every map* below. |
| **Impassable rock** | Mountain rock no army can cross, composing the map into rooms and passes the way the official maps do (on those, a median 23% of the ground is cliff). Each map draws its own shapes: *spurs* reaching in from the edge between the bases, *outcrops* round the middle, a *crown* (an inner ring of heights, open where each base's road comes in), a *divide* (one long ridge between the two sides of a 1v1 or a two-team map, with two or three gaps), or a ragged mountain *rim* - or a mix. The rock rises from a ragged foot and climbs to crags, never a flat-topped block. *Auto* lets the map choose (about one map in eight stays open); *None*, *Some* or *Lots* choose the amount: *Some* is one kind of rock, *Lots* always two together and about twice the ground (somewhat less where bases stand close) (with *None* there is also no rock wall between two sides and no mountain hold; sea cliffs, the map's frame and an uneven team's pocket stay). The rock keeps well clear of where the computer players build round their fortress (at least 650 from it; their buildings stand within about 500). Beyond that the land comes first: the rock may come close on one side of a base and stand further off on another, and the farm sites are found round it - only a base left short of its farm minimum has the rock pulled back round it. On a fair map every share gets the same rock, and a road always cuts a pass where it must cross. The result lists which kind was drawn. |
| **Relief** | How rough the ground is: *Flat*, *Rolling*, *Hilly*, *Mountainous*. It changes only the roughness, never which landform you get. Whatever the relief, mountains stay in scale with the armies, as on the official maps: ground that would stand far above the land the armies walk on nearby (about 175 game units, 260 deep in a mountain range) is lowered as a whole, its peaks and saddles kept. |
| **Forest** | How much of the open land is wooded, 0-100%; far left is *Auto* (the region decides - Mirkwood is dense, Rohan is open). The game draws at most about 1,200 trees, so past about 50% the woods keep spreading but their trees stand further apart (and a little larger). At 0% only a handful of lone trees remain. |


### Water & Sea tab

| Setting | What it does |
|---|---|
| **Land and sea** | The shape of the land against the sea. *Continent*: land to every edge. *Island realm*: one great island ringed by sea - not a disc but a ragged coast of gulfs, headlands and bays, the sea close behind every base. *Inland sea*: a sea in the middle (with an island in it when there's room), its shore wandering out in bays and long arms between the bases - roughly centred on a fair map, and the lower the Terrain dial the likelier it lies well off to one side, and the farther (never at Mirror, about 3 maps in 8 at Balanced, 5 in 8 at Natural, every map at Wild). *Islands*: every team - or every player in a free-for-all - on its own island across deep water (when a free-for-all's bases stand off the ring, each island lies away from its nearest neighbours, not round one sea in the middle); armies cross by ship, from the port every island gets. The computer players rarely take to the sea, so Islands suits games between people. *Island chain*: the same islands joined by shallow sandbars an army can wade - the land war, and the AI, work as usual. A bar bows with the current, swells and narrows, its crest showing pale sand under a hand of water; where two islands get a second bar it comes ashore well apart from the first, never alongside it. A bar is a short wade: across a wide strait the land reaches out in spits from both shores and the bar joins their tips. With three or more sides, islands that are nobody's lie in the open water between them - an isle of coves, a lagoon armies can wade, or a scatter of stones on a shoal - each joined by a bar to every island round it and most of them holding something to capture, a lair or level ground for another fortress. So a free-for-all fights over the middle, and can reach players across the map without marching through a third one's base (among eight players a base tucked into a corner behind two others may still reach only some of them). On island realms no long shoal is laid across the open sea; armies reach far shores by ship. *Coast*: the sea at every side's back - a shoreline of headlands and bays along part of the map's edge, land reaching the edge between, now and then a few sea stacks offshore. *Isthmus*: seas reaching in from the edge between the sides, so the land narrows to a neck armies must funnel across - two sides meet over a land bridge between two seas; more sides each reach a middle ground by their own neck. *Bay*: a long winding inlet between every two sides, its banks rising in cliffs along stretches; the land goes round its head. All of these keep every base joined by land. Every island gets a port (ShipWright), cut into the shore as a landing. On the other sea maps a base gets one only where a fleet built there does something an army on foot can't: carries troops to an enemy's door by a voyage clearly shorter than the march, reaches land no march reaches, or sails close enough to an enemy's base to bombard it - over water a ship can sail (deep, with room either side: not a ford, a river or a narrow arm). On Balanced and Mirror every side gets one or none does. So a coast with the sea at every side's back usually has no ports, and a sea between the bases has them. Ports stand well apart, never in a row on one beach. Islands are sized so each keeps its farm rings and a strait between them (the map grows as needed, up to 800 cells - more players, or more farm sites, need more room; the result says when the islands had to be small). *Auto* is mostly continents, now and then a coast, bay, isthmus, island realm, inland sea or island chain (with a Great lake, no isthmus or bay: the lake would fill the neck). On a 1v1, Auto draws island chains, inland seas and island realms less often - they wall the two bases apart - and a river runs along one flank as often as between the bases, so most 1v1s have a broad open front, as the official two-player maps do. Wherever two enemies would meet only through narrow ways, a further way is opened between them. |
| **Water** | See [Water](#water). |
| **Map size** | *Auto* suits the player count (480-620 cells, a little more when the map has a mountain frame). *Small / Medium / Large / Huge* are 400 / 500 / 600 / 720 cells (a cell is 10 game units). A size too small to seat everyone is raised for you, with a note. About a third of 1v1s, two-team games and free-for-alls are rectangles - 1.1 to 1.4 times longer one way, like the official Fords of Isen or Withered Heath - with the same area as the square they replace. Between two sides the long side runs from one to the other; a free-for-all's bases stand on an oval. Mirrored free-for-alls, uneven teams and underground maps stay square (they couldn't be shared as evenly or as openly otherwise). |


### World & Sky tab

| Setting | What it does |
|---|---|
| **Realm** | *Surface*, or *Underground halls* - a Moria-style delving of great halls and tunnels carved from rock. *Auto* may go underground under Moria (and rarely Erebor), but stays on the surface when you've chosen a *Land and sea*, *Landform* or *Water* setting, since a delving has none of them. A dwarf delving is built, not dug: square-cut halls and straight ways faced with the game's own Erebor or Blue Mountains masonry, gold-inlaid floors, carpets, shrines and kerbed chasms; goblin warrens and natural caves stay rough. Underground maps ignore the surface settings (they're greyed out). |
| **Caverns** | Shown when a map is or may be underground: *Chasms* (a chasm in every share, sheer-sided and black at the bottom as if it went down forever, crossed only on stone bridges where the tunnels meet them, with thin waterfalls pouring off their lips into the dark), *Underground lake* (a deep black lake filling the central hall, with an island shrine in the middle reached by a stone bridge from every tunnel, and arms of the lake reaching the cavern walls where falls pour in), or plain *Halls*. In a lake or halls delving the outer cavern of each base's share may be a *grotto*: a deep pool fed by a fall off its far wall, the way through it kept dry. Underground water and chasms can't be crossed except by the bridges: armies walk the deck itself, with deep water or the drop beneath it and a level landing at each end. A crossing where a bridge can't stand well (uneven banks, too long a span) is a plain causeway of rock instead, so armies always get across. Most square delvings are drawn whole, as one place, with the bases standing inside its larger spaces. A dwarf delving may be *a great nave*, *a processional way* to a throne hall, *walls within walls*, *halls cut as a rune*, *a city in the rock*, *stepped halls*, *two halls over a chasm* or *a mine still being dug*; a cave *one vast vault*, *a winding gorge*, *slots along a fault*, *a warren*, *a coiling way* or *a crescent cavern*. Dwarf halls stand on levels joined by ramps and have side chambers cut in the rock between them (tombs, forges, guard rooms, stores), many with a second door, so a chamber can be a way round. About half have a part that isn't finished: rough galleries or halls not yet squared off, with mine track and carts, ore in the walls, scaffolding and timber. How evenly a plan shares its floor follows the symmetry dial; one that can't seat your players fairly is put aside for another. The rest (rectangles, mirrored maps of any but two or four equal sides, and now and then by chance) are laid out room by room: a *ring* of halls round a central hall (a pillared great hall, a ring gallery or a warren), *crossroads* (broad processional galleries from a great hall out to gate halls between the bases), *mine workings* (veins branching from each base to junctions between neighbours, with dead-end diggings), *natural caverns* (no carved tunnels - chains of rough caves, wide and narrow by turns) or a *dwarf city* (streets and plazas round the middle). The result's realm line names the plan. In these, where the bases stand is drawn per map as well: round the central hall (two or more teams facing each other across it), or in *front lines* (each of two teams in a row along its own side of the map, a long battle ground between), *staggered* (a team's bases at two depths, one forward, one held back), and in a free-for-all an *arc* round a hub set off to one side (three to five players), a *two-depth ring* (every other base further out) or *corner keeps* (each base deep in the rock near a corner, with long ways in). Every side of a team game gets the same pattern; a mirrored free-for-all keeps to the ring, or corner keeps for two players (or four on a square map). The realm line names any of these. Most delvings are no longer one flat floor: by chance the bases' halls stand on *raised* shelves, the delving falls in *terraces* (the bases' halls highest, the galleries and outer caverns a level down, the great hall and battle caverns at the bottom), or everything stands above a *sunken middle*; wide, gentle ramps run down the ways between levels, every base's hall is level ground, and on a fair map every base stands at the same height. Water, bridges and falls keep the floor's own height round them; the realm line names the levels too. Most delvings also open a *battle cavern* between neighbouring bases - a broad open cave with a wide passage from each, kept clear of pillars - so armies have room to fight as well as tunnels to hold. Beyond its own hall each base's share has room to grow: usually two *expansion caverns* - big open caves, one tucked beside the base and safe to settle, one out towards the middle and fought over - each holding a lair, a site or an Outpost to take (a fair map gives every base the same number; a mirrored one the same caves); the underground lake comes up less often than the chasms and halls. The plan is fitted to the rock before anything is carved: halls keep walls of rock between them, tunnels are dug through rock rather than drawn across open floor, and floor no army could reach is left as rock. In a team game each team shares one great cavern on its side, with ways out on more than one side of it, and base caverns vary in shape (round, long, lobed, twin, pillared). Side rooms branch off the ways as dead ends. Some two-team delvings take a bolder form: a *rift* (a bottomless chasm across the delving between the two sides, crossed by bridges and narrow causeways of living rock) or a *descent* (both teams along the top, a wall of living rock between them, every way running down - to a front cavern just below the wall, the great hall or lake, and a battle cavern at the bottom - so the sides never meet across the top). Delvings with side chambers hide one to three *remarkable rooms*, about half of the others one in their most out-of-the-way places: a hoard of gold, a dragon lying dead on its treasure, a tomb with rows of columns and guardian statues, an old dwarf forge, or a spider's den full of webs and cocooned victims. The map's description hints at it, never where. A few dwarf delvings (most often over a rift) are a *Dwarrowdelf*: a vast great hall and every large floor raised on a forest of great columns, the rift deeper still with lava pouring off its lips into the dark, crossed only on causeways of rock. On *Auto*, underground maps get outposts and signal fires instead of Inns (a timber village house doesn't belong in a delving); an Inn count you type is still placed. The solid rock between the halls is black, as on EA's own cave maps, so the halls look carved out of the dark; nothing that grows or carries snow is set underground. Each delving is also one of three kinds, by region and chance: *dwarf halls* (planned - many-sided halls and square rooms, straight galleries, worked stone floors, rows of columns, banners, gold in the tombs, warm lamp-light; the mines at the edges left as raw rock with carts, wheels and timber), *goblin warrens* (dark and filthy - fallen columns, bones, webs, crude timber, a smoky red gloom) or *natural caverns* (bare living rock and fallen boulders, no masonry, cold light). Erebor and Dale lean to dwarf halls, Mordor and Isengard to warrens. |
| **Cave rules** | Underground only, *On* unless you turn it off: tunnel walls feel solid. Catapults and trebuchets need a clear shot, as archers and giants already do, so a hall can't be shelled through the rock from a tunnel its defenders can't reach; and every unit sees less far where rock crowds round it - about half as far in a narrow tunnel, as far as usual in an open hall. The rules are written into the map's own settings file (map.ini), so they change nothing outside that map. |
| **Atmosphere** | Weather and light: *Clear*, *Haze*, *Rain* (a light shower that keeps the land and minimap readable), *Snow*, *Dusk*, or *Shadow of Mordor* (one of Mordor's red, copper or ashen suns). *Auto* follows the region. |
| **Roads** | How the routes between bases look: built *Roads*, *Footpaths*, or *None*. The routes themselves (graded, clear of trees) are always there for armies. *Auto* builds roads in settled lands and draws them by the land: nearly every route in settled country, fewer in the wilds, few or none in a marsh, and never a road where an army can't walk: over deep water or steep rock it steps aside to a ford or gap close by, or it isn't drawn there. A paved road never runs into a marsh: near marsh ground it goes on as a trodden track. Routes that run side by side share one road, joining and parting like a Y. Where a main route fords a river in settled land, a stone bridge may span it, now and then: armies cross on the deck, the water under it deep, and where the ford is wider than the bridge they can still wade beside it. Two bridges never stand side by side: where two routes would cross at one place, one bridge serves both. |
| **Settlements & camps** | Hamlets with houses and fields, and camps - as a percentage of what the region usually has (0-300%). 0 means none. |
| **Signature places** | The places a map is remembered by, and *mountain holds* (both described further down). *Auto*: most surface maps get one place, some two, and a hold by region. *More*: one for sure wherever the land has room, often two or three - they choose their ground before the villages and camps do, and the result says so if none fits - and holds two and a half times as likely. *None*: neither. Surface maps only. |
| **Ruins, monuments & old battlefields** | Ruins, monuments, battlefield wreckage, and the central landmark - likewise. 0 means none, landmark included. |

At 200% twice as many are planned as at 100%, at 300% three times as many.
Raising either slider never gives fewer of anything, and moving one never changes what
the other gives. On a crowded map not everything asked for may fit; the result then says
"2 of 3" against that feature.

### Symmetry & Feel tab

| Setting | What it does |
|---|---|
| **Base layout** | Where the fortresses stand. *Auto* (the default) draws one by chance - see *Free-for-all layouts* and *Team layouts* below; the ring is one of many, and rare near *Balanced*. Or pick one. Free-for-all: *Ring*, *Free* (anywhere, each base with about the same ground), *Grid*, *Dice*, *Rows*. Teams: *Arcs*, *Front lines*, *Staggered*, *Corner camps*, *Team camps* (three or more teams), *Mixed*, *Crossed*. A pick is used at any symmetry setting, Mirror included (a grid's equal cells are as fair as a ring); one that can't work for these players or this land (a grid for 5 players, team camps for two teams, any team pattern on *Islands*) is replaced by one that can, and the result says so. On *Auto* size the map grows if the pattern you picked needs the room. |
| **Symmetry** presets | *Mirror match* (90: exact copies, for competitive play), *Balanced* (60, the default: natural land, each share its own, kept fair), *Natural* (40), *Wild* (10: anything goes) - set the four dials below together. |
| **Terrain**, **Fortress positions**, **Creep lairs**, **Capturable sites** | The four symmetry dials - see [below](#the-symmetry-dials). |
| **Look** | *Auto*, *Mirrored* or *Varied* - whether a fair map's shares are exact copies or each dressed its own way. See [below](#the-symmetry-dials). |
| **Geography** | How much the land of the place you picked shapes the map - see [The Geography dial](#the-geography-dial). |

### Objectives & Seed tab

**AI fortress sites** - *On* (the default) puts invisible markers on the map that show the
computer players where a new fortress fits: flat, open ground near each base, off the main
routes, clear of farm sites, lairs and buildings (one or two per base where there's room, nearer
home where the map is tight; about half of the smaller maps have no such ground at all). They are the game's own markers for this (you never see them in
a game); the computer players otherwise rarely build a second fortress except where a beaten
player's stood. New and still being tested in games - turn it *Off* if the computer players
behave oddly; Off makes exactly the map you'd get without them.

**Farm sites per base (at least)** - 1 to 10, or *Random* (drawn from the seed: usually 4
to 8, now and then as lean as 1 or as rich as 10; the result says which). The computer players build farms *only* on these marked sites, so fewer
sites means a weaker AI economy; you build wherever you like, so they don't limit you.
Each base gets this many, plus up to five more where they fit (at most 14): the default 6 gives
about 11. As on the official maps (4 to 14 a base, out to ~2,400 from the start), some are outer
expansion farms towards the flanks and the middle - worth fighting over - and some are packed closer
together at home (a farm crowded by its neighbours yields less, but the AI keeps building). None stand
within 900 of another base. Beyond them, **field farms** are marked all over the map wherever the ground
already suits a farm (nothing is levelled for them) - up to five a base, fair between the bases - so the
computer players, which take the free farm site nearest their own fortress, spread out across the map once
their home sites are farmed. The land is made first and the sites fitted to it, and they
leave the woods alone: a farm built in a wood clears the trees it stands on, so no ground is
cleared for the sites (only rocks are kept off a site's own spot). Nor is the ground reshaped for them: a site
goes only where a farm can already stand (the game builds only on ground that rises and falls no more than a
little under the building), moved a little to find such ground or left out. Only a home site a base needs to
reach its minimum, taken on rough ground as a last resort, has the ground under the farm itself levelled. Hamlets,
ruins and scenes keep off the sites, and a site whose ground something beside it tilted is left out at the end. A low number lets an Auto map be a little smaller - tighter, more
cramped maps; 8 or more keeps the rock a little further off. If a base can't fit its minimum,
the impassable rock round it is pulled back, the generator looks further out on rougher
ground, and the result warns if it still falls short. On island maps (Islands, Island chain, Island realm) a
shortfall is made up with Outposts instead - capturable sites that bring in resources
quickly: every base gets one (two if it is three or more sites short) on its own island,
the same for every player. At the default minimum (6) or *Random* that comes with no warning;
a minimum you chose yourself is answered plainly: the result says how many fit and that
outposts were added.

Exact counts per creep lair type (Warg, Cave troll, Spider, Barrow-wight, Fire-drake,
Goblin...) and per capturable site type (Outpost, Inn, Signal fire, ShipWright). Leave a
box blank for *Random* (the region's own creatures first - wights near the Shire, spiders in Mirkwood - with others
among them, at a stock-map density), or type a
number; 0 means none. A map holds up to 10 sites in all: ask for more and it takes 10, leaving out from the kinds you asked for most, and says so. Left to Random, a map gets as many lairs as
suit its size, up to **Max lairs** (16 unless you change it) - sometimes fewer: lairs fill in
round the map where they fit, they never reshape it.

**Garrison towers** - ruined towers any player can fill with their own units, as on the
official War of the Ring maps (empty when the game starts, like theirs). They stand only where a
tower means something: by a bridge or a ford, at the mouth of a pass, or on a rise looking
down on a route - never out in open ground and never in a base (at least ~950 from every
one). On *Auto* about one map in two gets them, where the land has such places; on
*Balanced* and *Mirror* maps every base gets one at about the same distance from it, or no
base does (so they are rarer there). Pick a number and that many are placed as far as the
land allows, and the result says if fewer fitted (beside a route between the bases, when
the places that mean something run out; on a small map a typed
number may also stand a little nearer a base, never within 900, or further from the roads). *None*: no towers. (The towers by an uneven
team's passes, under *Help for the smaller side*, come on top.)

**Lair nests** - a nest is 2-5 lairs of the same creatures packed together (three most
often), usually the region's own and far from the bases: a harder fight for a bigger reward
(lairs are all the creeps', so a nest never fights itself). On *Auto* nests are something
special: most maps have none, a few have one, and two to four are rarer still (never more
than **Max nests**, 4 unless you change it); an Auto nest comes out of the map's lair count
and only grows where there's room. Pick a number and that many nests are made, on top of
the count, wherever they can grow from the map's lairs: one that has no room at its size is
made smaller, down to two lairs together (the result says if some still didn't fit).
On a fair map every base gets the same nest; on *Balanced* maps that share out lairs by
kind, Auto leaves nests out, and nests you ask for grow by the side with the fewest lairs a
head so far. On *Balanced* each base's share of lairs stands on its own side of the map
where there's room, not at a neighbour's door. Lair counts you type are honoured however many - a small map
crowded with trolls is your call: what doesn't fit the usual places is squeezed in wherever
there's room (the result says how many), always far enough from every base that no guard
reaches it at the start, and from each other so no two lairs' guards meet. Lairs normally keep
well clear of the bases (780-1,050 units depending on how crowded the map is, like the stock
maps). Ports (ShipWrights) need a lake or the sea; one chosen at random goes only where a fleet is worth having
(the same test as the sea maps' ports, above) - never on a pond, a river, or a pocket of deep water a ford or a
sandbar shuts in. A port you ask for by number may stand on any lake.

**Seed** and **camera height** are at the foot of this tab:

| Setting | What it does |
|---|---|
| **Seed** | The same seed, settings and spot give the same map again. Blank picks a new one each time (and avoids repeating the last two landforms). **Roll** fills in a random seed; **Keep seed** on a result copies its seed here. |
| **Camera zoom-out height** | How far the in-game camera can zoom out. Empty means 650, what the community maps use. Type a number to choose your own (stock maps use 300); Settings can make your number the default. |


---

## The symmetry dials

How alike every player's share of the map is - split into four dials so you can, say,
keep the land natural but give everyone identical lairs.

**Terrain** - the ground, water and roads.

- *90 and up* (*Mirror match*): every player's share is the same land, turned to face
  them (each "wedge" of the map is a mirror image of the next). Rivers run the same way
  past every base; lakes are shaped the same towards every base; roads are the same route
  turned, so their fords match too.
- *About 85 and up*: the rock, water, coasts and roads are exact copies for every share;
  the land itself blends from mostly mirrored to wholly mirrored.
- *Below about 85* (*Balanced* is 60): each share has its own rock, water and coast - at 60 the
  land is only about half drawn from a turned copy, and at 50 and below none of it is, so a
  Balanced map is no ring of matching slices - and from about 55 up the map is kept fair by checks instead: what each side's land
  can earn is measured by the game's own 1.09 rules (the opening's six farms, and the whole game's) and a lopsided map
  is made again (up to four more tries, each judged a little less strictly than the last, so no map takes forever),
  and every share gets the same kinds of lairs and sites at similar distances.
- *3, 5, 6, 7 or 8 players*: a square map can't be split evenly between them (its corners
  give some players more ground), so a mirrored map (about 85 and up) gets a ring of mountains in the
  corners - the playing field becomes round and every share equal (measured within ~5%).
  The map is made a little larger to make up for it.
- *Low* (*Natural* 40, *Wild* 10): natural, unmirrored land, freer the lower the dial: the
  centrepiece (hill, crater, great lake, inland sea and its isle, the crown of heights, the
  landmark) moves well off-centre, the rock masses run their own ways
  about their own middle, and (with Fortress positions low) the bases leave the ring. At 0
  nothing follows the ring.
- Teams of equal size share the map between teams (a 2v2 is mirrored team against team).

**Uneven teams** (3 v 5, 1 v 3...) can't be mirrored. An uneven match is usually a few
people against more computer players, so the smaller team gets a *defensible pocket*:
its bases and farm rings sit behind a wall of mountains, crossed by only a few narrow
passes - a small army can hold them while the larger side has more ground to cover. The
wall is drawn as land, not with a compass: it runs out past the farms where the other side
is far and nearer halfway where it is close, winding, bulging out and biting in, thicker
and thinner along its length, its crest a chain of peaks and saddles; each pass is cut
square across it.
The roads go through the passes and never cut new ones; a river through the wall runs in a
deep gorge. How much help depends on the **Terrain** dial: from *Balanced* up the pocket
has one to three passes, fewer the steeper the odds (1 v 3: one pass; 3 v 5: two); lower
it opens up (*Natural* has a loose one), and at about 10 (*Wild*) there's none - a raw map. Each pass is drawn its own way:
a plain gap in the wall, a winding defile between steep walls, a low saddle over the ridge,
or the ruins of an old wall with its broken stones strewn about. They vary in width and
length, and a lone pass is always wide enough for a real fight - never a one-unit squeeze.
The result says how many passes it has. (Not on *Islands* maps, where every team has its own island anyway.)
A pocket of two or three players whose passes still make one way in (two passes side by side, or one
blocked by water) gets one more pass cut through its wall elsewhere, so the smaller side always has a
second door - a lone player's single pass stays as it is.

**Ways through the land.** Neighbouring enemies never meet through just one way: where the land
leaves only one - an isthmus neck, the one sandbar between two islands, the land round the heads of the
bays, a gap in a ridge, a single tunnel out of a hall - a second way is found well away from the first
(at least 1,000 or so apart) and opened in the land's own manner: a pass cut through rock, a shoal or
a chain of sandbanks and islets across water, a ford over a river. It's a road like the others, it
bends like one, and on a mirrored map every share gets the same. In a free-for-all of four or more,
every player can also strike at the players across the map, not only at their two neighbours: where
the land doesn't already allow it without marching through a third player's base, a way into the middle
is opened - to an inland sea's isle, a holm raised in a lake, the floor of a crater - and the far
players meet there, over ground worth holding.

**Look** - on a mirrored map (Terrain about 85 and up), how the matched shares are dressed.

- *Mirrored*: every share is an exact copy, turned - the classic tournament look.
- *Varied*: each share is dressed its own way while playing the same. A rock that blocks
  a patch of ground may be a butte in one share and a cluster of crags in the next; a
  gentle rise may be knolls in one and a dell in another. Each river arm winds its own
  way within the same room; each share's pond or spring pool has its own shape with the
  same area of water; small rises and the woods' pattern differ. The big shapes - the
  landform, the mountain frame, the bases, roads, lairs and sites - stay matched, so the
  room to build, the routes and the distances are the same for everyone (measured: the
  walkable share of each base's land differs by under 3%).
- *Auto* (the default): Varied, unless Terrain is 90 or more. The *Mirror match* preset picks
  Mirrored.

**Fortress positions** - where the bases stand.

- *90 and up*: the layout exactly as drawn - a perfect ring (or, for teams, matching arcs),
  or the exact cells of a grid, dice or rows (see **Base layout**).
- *About 75-89*: a ring loosens a little; a grid, dice, rows or team pattern keeps its exact places.
- Lower: scattered more and more - turned round the map and pushed in or out at random -
  always keeping room for every base and its farms. Gentle at 60, very irregular at 0.

**Creep lairs** - the neutral monster lairs.

- *90 and up*: every base gets the same lairs in the same places relative to it (same distance,
  same angle). If an exact copy lands on unusable ground it may shift slightly (up to
  200). A count that can't be shared evenly is rounded - the result says how many were
  left out.
- *About 55-89*: every base (every team, in even-team games) often gets the same kinds
  of lair (about half of *Balanced* maps, mostly those of two teams; *Mirror* always does) - each at a
  similar distance, though not in the same places. The count is rounded to whole sets
  for this (one of each kind per base), so it can be a little more or less than usual.
  Lair nests are left out of these maps.
- *About 50*: each lair goes where it evens out the distance to the nearest lair for
  every base; the kinds are a mix, by chance.
- *0*: anywhere on usable ground, near or far.

**Capturable sites** - outposts, inns and signal fires, the same way as lairs. Two of a kind stand well apart
where the map has room (not two inns side by side), and different kinds keep some room between them too. Ports go wherever the lake shore is.

Lowering the dials makes a map look more natural and play less evenly; the app only warns
about uneven income from the land when you asked for a balanced map.

---

## The Geography dial

Under the symmetry dials (but not moved by their presets). It says how much **Auto**
listens to what really lies around your spot on the map of Middle-earth - the sea, the
great lakes and rivers, the mountain ranges, the deserts, marshes and forests:

Each region has odds of its own for the land against the sea, the water and the landform: Rohan is mostly open plains
with braided rivers and seldom a sea, Gondor coasts and hills, Rhûn its inland sea, Harad dunes and a long coast, Fornost
marshes and Lake Evendim, the Ettenmoors ridges and vales. A spot between two regions gets a mix of both. The dial sets
how far those odds count, and how much the exact spot adds to them:

- *0*: neither the region nor the spot matters - every kind of land is about as likely anywhere.
- *50* (the default): the region's own odds, leaning toward what lies right beside the spot. About one Rohan map in
  four has a sea; about two in three of Gondor's do. Every kind still turns up now and then.
- *100*: whatever sets the region apart comes up most, and the exact spot counts fully - a spot on the coast of Belfalas
  is very likely a coastal map, one by the Sea of Rhûn an inland sea.

Anything you pick yourself is always made, wherever the spot and whatever the dial: ask for a sea in Rohan and you get
one. The dial only decides what is left on *Auto*. Underground maps lie under the
mountains (any range, Moria and Erebor most of all), whatever the dial. Under the spot, a
line says what is around it ("The sea to the west · the Blue Mountains to the north-east").

## What shapes every map

Beyond the landform, each map draws several things of its own by chance, so no two look alike - even from the same spot:

- **More than one main feature.** Besides its landform, a map may hold one to three more big shapes - a hill, a
  plateau, a crater, a lake in a hollow - smaller than the landform's own, away from the bases and from each other.
  Bigger maps get more of them. A fair map repeats each one in every share (the same shape, turned); a looser one
  puts each wherever it fits. On a map of two sides (two teams, or a 1v1) the landform's own hill, plateau, crater
  or basin needn't sit in the middle: by chance it stands as a pair on the flanks, or one before each side, and
  the middle is left open.
- **Waterfalls.** Where the land already makes a cliff rising from low ground near the water - a plateau's rim, a
  terrace, a bluff, the frame - a stream may run across the top from a tarn and pour over it into a pool below.
  The step is sheer where the fall stands, and there's water above it and below it, never a fall out of dry
  rock. Most maps with such a cliff get one or two, some none; a fair map gets the same falls in every share.
  The stream is about as wide as the fall where it goes over, and wider further back, with banks above its
  water all the way; where the land falls away beside it there is no fall. Nothing grows in the
  pool or the stream.
- **Water of its own kind.** A map whose water is a braided river, a marsh, scattered pools or a great lake
  doesn't get extra ponds on top; the ordinary rivers-and-ponds maps do. Middle-sized lakes may be twin pools
  joined by a neck or a crescent, not only an oval; long meres bend and widen along their length, and a
  stream joining a pond to a river wanders as a stream does. Gullies and dells stay dry hollows.
- **Rock between the sides.** On a team map the mountain spurs and the ridge with passes run between the two
  teams, not between teammates - also on uneven teams and below Balanced, where the ridge couldn't be made
  before.
- **Falling snow.** Left on Auto, snow falls only on a map with snow on its ground. Pick *Snow* yourself and it falls
  anywhere.
- **Snow.** Snow lies a set height above the bases' own ground, so how snowy a map is follows its region, not
  how high the land happened to be drawn: snow on the Ettenmoors' rises, Moria's mountains snow-topped, Erebor
  green with snow only on the highest crags, as on EA's own maps. It lies on peaks, rims and slopes: a broad flat
  table just over the snow height stays bare on top, with snow along its edge (only well above it is the high ground
  white all over). Where snow meets grass it thins out
  over a broken band of snowy earth, and bare rock up by the snow is snow-dusted, not a hard white edge.
- **Grown features.** The generator reads the land and grows a few bold shapes where it already leans that way: an existing rise
  made into a long bluff, a rift or gorge along the low ground, a mountain ridge along the high ground (crossed at passes;
  a rift's sides wander in and out as it goes, never two ruler-straight walls),
  flat-topped mesas or a great plateau on the highs, hollows in the lows, a broken crater wall, tablelands at different
  heights, long swells. The region leans the odds - ridges in the mountains, long steps in Rohan, tablelands in Harad.
- **Levels and ground.** Most maps stand on two to four levels. The ground itself is smooth, rolling or rugged by chance.
- **Bases at their own height.** A base's yard is level for the fortress and its first buildings (out to about 400-550,
  as on EA's maps), and the land comes back round it within a few hundred more; bases needn't all stand at one height -
  one may hold a rise, another a valley floor.
- **The frame.** Mountains, low hills, a cliff wall, or woods closing in at the edge.
- **Size.** On Auto, a surface map is sized by the land you can play on, like the official maps: each player gets about 1.3 to 1.5 times as much dry ground they can walk on as on EA's multiplayer maps, so a map with a lot of water or mountains is larger overall and a dry open one smaller. It is never smaller than its bases, farms and islands need, or than the water you asked for (a great lake, pools) or a coast's sea needs. The land's shapes - hills, ridges, coves, ponds, landform pieces - are drawn to the map's size, so a smaller map is as full as a larger one, each thing a little smaller; it keeps the lairs and sites a player had before, a little closer together. A size you pick (Small to Huge) is kept as picked, and underground maps keep their own sizes. Below Mirror, maps for 7 or 8 players are about 15% wider, so their bases have room to stand somewhere other than round the edge. About a third of the maps that can be are rectangles (two-sided games, and free-for-alls below Mirror - those of 6-8 players too, never on a ring then); half the 4-player Mirror maps put each base in a corner, so the land is mirrored across the map's own axes - a square map of four corners.
- **Free-for-all layouts.** Three or more players need not stand on a ring: below Mirror, a free-for-all on any land may
  be laid out *free* (each base drawn anywhere on the map, kept apart, drawn again until each has about the same ground -
  never nudged back into a ring; the likeliest near *Balanced* and below), as a grid, a dice (corners, sides, one in the middle; no base in an inland
  sea's middle) or staggered rows (on open land and islands: a coast or bay's sea lies along the edges rows hug). The ring comes up less the lower the Fortress dial - about one map in ten near 50 (one in five for 3 players, who have fewer layouts), as often as the others from 90.
  Where some bases would
  face more enemies directly than others, a barrier of rock (a ridge, or a mass in the middle) closes just enough of those
  fronts that every base faces about as many - never fewer than two. Blocked neighbours still meet the long way round, and
  no road crosses a barrier. Each base gets its own share of sites and lairs, near it. (Rock: None means no barriers.)
- **Team layouts.** Team games aren't always two arcs facing across the middle. By chance the teams stand in *front
  lines* (each team in a row along its own side, a long battle ground between), at *staggered* depths (one base
  forward, the next held back) or in *corner camps* (each team gathered towards opposite corners, a long diagonal
  between). Below Balanced two more may come up: *mixed* (each side its own shape - a row against an arc, a camp
  against a row) and, on open land, *crossed* (teammates on opposite sides of the middle, an enemy between them).
  Three or more teams, even or not (`2,2,2`, `2,2,3`, `3,3,1`), most often stand in *team camps*: each team
  gathered at its own corner or side of the map, the camps placed where enemies stand farthest apart - no ring round
  the middle. Camps grow rarer towards Mirror and never come at Mirror itself, where the land is copied share for
  share. The arcs come up less the lower the Fortress dial. From Balanced up two sides get the same pattern,
  mirrored. Away from the arcs the land leans to ridges, valleys and
  open ground rather than one great feature in the middle. Islands keep an island a team.
- **The front between two sides.** On a 1v1 or a two-team map, how the two sides meet is drawn per map as well: about
  three in ten stay open ground, as the land made them; the rest raise a ridge of rock along the line between the sides
  with *two ways* through it, *three ways*, *two narrow passes* through a thicker ridge (never on a 1v1, whose ways
  are kept wide), or a block across the middle with the ways round both its ends (*flanks*) - two or three crags
  with lower rock saddles between them - or, instead of rock, a *river* along the line, too deep to wade, crossed
  only at two or three wide fords. Ridges are bold, and bolder on bigger maps. The roads go through the gaps. A
  ridge is never laid where it would leave only one way between two enemies, or cut a base off: it is tried again
  with wider ways or one way fewer, and if that fails too the land is left as it was - nor where a river
  or strait already parts the sides, nor on uneven teams (their pocket has its own walls). On a fair map both sides
  see the same ridge.
- **Woods of a base's own.** Most bases have a wood or two near them, among the farm sites or over a road, so the
  ground round a fortress isn't the same open plain on every map; how many and where is drawn per map (on a fair
  map every base alike). Where the region has few trees, these woods are small too.
- **Groves by the roads.** Out in the ground between the bases, a map may have a few small woods right beside its
  roads - a few dozen trees on one side, now and then both - where units can wait hidden for whoever comes along,
  more often by a ford. None to four a map by chance (on a fair map every share has the same); thinner in open
  country, none where the land has almost no trees. The road itself stays clear.
- **Life.** Each place gets the life that belongs there: livestock grazing by the hamlets (sheep in the Shire,
  horses in Rohan, goats in the hills), a village green of grass, flowers, hedges, fruit trees and a corn patch,
  ripples, fish, ducks and egrets on rivers and lakes, waves along the sea, deer and boar in the woods. Bones and
  crows only where something happened - battlefields, lairs, dark lands. Herds mix their animals' looks, and a
  village's houses all differ. Cottages, halls and huts stand loosely round their green; stone town houses and dwarf
  halls are built to a plan - along a street, round a square they face, or in an even circle. A land's people don't always build
  alike: Gondor may have a town of narrow houses wall to wall along a street, Dale a lake town on stilts by its water, the
  elves houses with walled gardens. Nothing the game can't
  draw is ever placed (no missing-texture pink). Nothing grows or grazes inside a house or a wall: the green, the clutter and the
  beasts keep to the ground round the buildings, and off the paths. A path comes up to a village, a camp or a ruin
  and stops at its edge rather than running through its houses and tents. It goes round a cliff, not up it, and
  no shrub, tuft of grass or loose rock is left standing on it.
- **Landmarks.** Now and then a map has a landmark where the land suits it: a tower on a high rise, a mill on a
  stream by a hamlet, a lighthouse on a lake's open shore (not a marsh or a pond), a dragon's lair in a northern cliff, a shipwreck on the coast, great
  bones in a wasteland (a dragon's bones only in dragon country). A landmark stands on level ground, never half
  buried in a slope, and never twice on one map; a hamlet's water mill stands on its water, a couple to a map at most. The famous places are very rare - most maps of their region never see one.
- **Signature places.** Most maps have one place you'd remember them by, some two, never two alike: an elven retreat,
  a great mallorn, the Shire's party tree, old standing stones, an avenue of kings, Arnor's fallen gate, a
  broken aqueduct, a forest of stone pillars, a field of great beasts' bones, goblin towers, a tower of the enemy, a
  broken square of the old city, the dwarf lords' waymark, an Easterling waypoint. Most come in several forms - the stones may be a
  dressed ring round an altar, a rough ring, a horseshoe or a long row - so the same kind of place seldom looks the
  same twice. Each belongs to its own lands and stands clear of the roads, the bases and any other such place. They are scenery: nothing in them fights or can be captured. With both
  *Settlements* and *Ruins* at 0 there are none, unless **Signature places** is on *More*; *None* leaves them out.
- **Wild caves** (goblin and natural) each have a character: pale limestone full of stalagmites, drowned and mossy, ice,
  ember-lit black rock with glowing stones, earth grown through with roots, rust-red, a spider's old lair, goblin filth or
  plain grey stone - its own ground, walls and light, likelier where the land above suits it (ice under Moria and the
  Ettenmoors, roots under Mirkwood). On the floors stand formations of its own stone - a great column with its young about it,
  a curtain, a broken ring, a thicket, a fallen piece of roof - and in a goblin warren hovels round a fire, drums, cages and
  heaps of plunder. Dwarf halls keep their masonry. Each hall there has a purpose - feasting, arms,
  treasure, stores, craft, the dead - and is furnished for it: stacked vats, cupboards and ovens along the walls
  between the torches, long tables on carpets, a gold floor, a tomb aisle, lit statues down the ways; where they
  still dig, miners' camps, timber, spoil and ore. Armies walk through the furniture and a building clears it.
- **Villages and camps** are laid out in several ways: cottages round a green, strung along a bending lane, about a
  farmyard or in two clusters; tents in a horseshoe, in two rows, round three sides of a yard, in one line, each few
  men at their own fire, or in the lee of their wagons.
- **Ruins, monuments and old battlefields** say what they were. A ruin may be a street of broken houses, a city gate, a
  temple, an arcade, a bell tower's court, a shrine a tree has grown out of, a walled garden, a mossy cloister, the winding stair
  of a tower that is gone, a sacked town, a burnt farmstead, an old watch or a black keep, in the stone of its land, with snow
  on it where it stands in snow; in dwarf country a fallen hall, a pillared road, a guard chamber or a ring of pillars. A statue may stand in a ring of low steps, before a half circle of wall, in a walled
  court, among the old kings, over the stones of those who fell with it, in a planted grove or at the end of a way
  through an arch, often on a low rise. A battle leaves a broken line of stakes, wagons drawn up in a ring, wrecked
  engines, a train caught on the road, a last stand, rows of graves under swords and headstones, a burnt camp, a barred
  road broken through, two hosts' standards face to face, a field of spikes or a copse burnt black - on trodden earth,
  a great wreck and a standard among it, fresh or so old that only bones are left. A map doesn't use the same one twice
  while there are others.
- **Mountain holds.** In dwarf country often, elsewhere now and then, a dwarf hall is cut into a mountain of its own:
  masoned walls, a stone floor inlaid with gold, and two or three gates out to the land. It is level ground
  like any other, so farms, a lair or an outpost may stand inside - a place worth holding. None on Mirror; on
  Balanced it lies about as far from one side as the other.
- **Islands and islets.** Islands come in many shapes - headlands, inlets, long or crescent isles - and the open sea may
  hold a few small islets without a base: one with a capturable site, a lair, a nest of lairs, or level ground for another
  fortress. You reach them by ship (or a sandbar on island chains); on fair maps every side is as near one as the others.

## Water

| Water setting | What you get |
|---|---|
| *Auto* | Whatever suits the region - often a river or streams, sometimes ponds or a lake; dry in Mordor and Harad far more often than elsewhere (about two maps in five there). |
| *None* | A dry map. |
| *Streams* | Shallow streams you can wade anywhere. |
| *Rivers & fords* | At least one deep river; armies cross at fords where the roads meet it. Where a river parts two enemies there is a second way over - another ford down the river, or a road far round - so one crossing never decides the game. |
| *Braided river* | A wide gravel bed of several shallow channels with islands - wadeable almost anywhere. |
| *Rivers & lakes* | Rivers or streams, plus lakes for every player (ponds in each share of the map, or one in the middle). The water hangs together the way it does in nature: a lake may sit on a river's course, or a stream may flow from it down to the river; now and then one is a lone mountain tarn. |
| *Great lake* | One big lake: round a central hill or plateau as a moat (the hill an island, a causeway facing each base), in a crater's floor, or in the middle of open country. |
| *Scattered pools* | Many small ponds. |
| *Marshland* | Low ground broken into shallow pools and reedy hummocks - slow, but wadeable. Open meres in one stretch, reed beds with a few pools in the next. Its edge wanders and the ground eases down into it, no sheer bank. |

A river or stream rises at one edge of the map and leaves by another, its course through the land between the
bases. Now and then one runs near the edge, inside it.

How deep water behaves in the game: water more than 6 deep blocks armies; less can be
waded. Lakes and rivers are deep bank to bank - only a narrow shelf along the shore can be
walked - and the water darkens with depth, so a ford looks shallow and a river looks deep.
Streams, braided rivers and marsh are kept wadeable. Roads go round lakes rather than
across them. Rivers and streams flow (their water drifts downstream, between their banks); lakes,
ponds and the sea lie still - a lake barely stirs, the sea drifts slowly - and a river's current ends
where it pours into a lake or the sea.

On a mirrored map a river can't simply run edge to edge (it would favour someone), so the
same channel runs down every gap between the bases - straight through to a pool in the
middle, from the edge to a spring-fed tarn, out from a central pool as a star, or swirling
as a pinwheel. Where the gaps are too tight for a river they get streams, or every share a pond of its own; only a
river you asked for may then cross the map on its own. A 1v1 gets one river straight across.

Ports (ShipWright sites) appear only on lake or sea shores, and at random only on water big enough to sail somewhere.

---

## 3. The result

A forged map opens in the **Forged Maps** room. **Inspect** shows one map in full; **Gallery** shows
every map of the session as cards (star the ones to **Keep**, discard the rest from the grid, or show
*Kept only*); **Compare** puts two or more side by side. **Discard others** throws away every map you
haven't starred. **Load custom map** opens any other map - one in your Map Library, or a `.zip` or
`.map` file on your PC - to look at it the same way, without installing it.

The map's **name** and **description** are written last, from the finished map: the name is in the
language of its region and says what the map most is (an isle, a ford, a gorge, deep halls...), and the
description - shown under the name and written into the map - tells what is really there: where the river
runs and the ground stands high, how many ways lead between the bases, which lairs and sites wait, the
weather. A name already used by a map in your Maps folder, or by another map you forged this session, is
never given again; the name box's suggestion button offers another that fits the same map.

- **Plan** - a top-down picture: ground colours, relief, water, woods, roads (solid) and
  footpaths (dotted), farm sites (yellow squares), lairs (red triangles), capturable sites
  (white dots), hamlets and ruins (brown squares), and the bases (coloured circles).
  The **Show** buttons under it lay an overlay over the plan, read from the finished map itself:
  *Buildable* (level ground where buildings and farms can stand, steep but walkable ground, impassable
  ground), *Walkable* (where armies can go - cliffs, rock and deep water in red, fords and other
  wadeable water in pale blue), *Elevation* (low to high, with contour lines) and *Water depth*
  (shallow water armies wade, deep water only ships cross). *Plan only* takes it off. The *Clash heatmap*
  glows where armies from different bases are likeliest to meet, worked out from the real walkable ground
  between the fortresses. **Measure** (M) lets you drag on the plan to read a distance in game units and
  how long a march it is; **Enlarge** opens the plan nearly full screen.
- **Lobby minimap** - the preview the game shows in the skirmish list.
- **Where it's from** - your spot on the map of Middle-earth.
- **3D** - look around the map in 3D before you install it: the ground with the game's own
  textures (read from your BFME2 install), its hills, water, light and weather haze, and the
  bases (castles in the players' colours), lairs (red), capturable sites (white and blue),
  farm sites (yellow), buildings, trees and rocks as simple shapes. Drag to move, right-drag
  (or Shift+drag) to turn and tilt, the wheel to zoom; WASD or the arrow keys move, Q and E
  turn, 1-8 jump to a base, Home shows the whole map again. **Full window** fills the window
  (Esc to return). Point at a base, lair or site to see what it is. The trees and buildings
  are stand-ins, not the game's models: the shape of the land, the water and where
  everything stands are the map's own. If your PC can't draw it (no WebGL 2), the tab says
  so and the Plan still shows the map.
- **Game view** - pictures of the map as the game engine itself draws it: the game's own
  models, trees, buildings, water and light (an overview, a view across the map, the map
  from each of its four sides, and each base - the fortresses appear only once a game starts). They are made in the background
  after Forge, so nothing waits for them: the tab shows *Creating 3D view...* with its
  progress, then the pictures (click a thumbnail to see it large, or step through them with
  the arrows on the picture or the Left and Right keys), usually 10-25 seconds
  after the map. A map you open again shows them at once. They come from OpenBFME's engine
  reading The Rise of the Witch-king 2.01 files (with BFME2 1.06's): if RotWK isn't installed
  the tab says so first, with how to get it; if its files aren't found,
  or the engine isn't set up on your PC, the tab says what's needed and how to get it, with
  **Check again**; the 3D tab works without them. Map Forge only reads the game's files -
  it never installs, patches or downloads anything for the game, or writes to its folders.

  In the installed app the engine is an optional part you choose in the installer
  (**Game engine view**, ticked unless you pick *Map Forge only*). It is its own download of
  about 100 MB, fetched only when it isn't installed already: updates to Map Forge keep it and
  download it again only when the engine itself changes, and an update keeps the choice you
  made. Left out, the tab and the 3D view's **Engine view** button say so; run the installer
  again and tick it to add it. The first picture after installing takes a few minutes longer:
  the engine prepares itself once and gathers the game files it reads into its own working
  folder - on the same drive as the game these are links to the game's own files and take no
  extra space; on another drive they are copies. It needs a graphics card that can run Vulkan or
  DirectX 12, as nearly every PC from the last ten years can. Uninstalling Map Forge removes the
  engine and that working folder (your maps and settings stay); the game itself is never touched.

The facts beside it:

- **Region mix** - the blend the map was drawn from.
- **Predicted clash hotspots** and **Contested objectives & creep race timings** - where the fighting is
  likely to start, and which lairs and sites each base can reach first (point at one to light it up on
  the plan).
- **Playability** - every base can reach every other; every AI farm site is reachable;
  the ground round the bases takes buildings, by the game's own rule (level to within 10 under the
  whole footprint, clear of cliffs, water and walls); how evenly the land's income is shared; each base's
  core farm sites (within 1,500 of its fortress) - on Balanced and Mirror a map whose bases
  differ by more than two is made again and the more even one kept.
- **AI farm sites per base** - the markers the computer players build farms on (stock maps
  have about 9).
- **Lairs**, **Capturable sites**, **Features** (with "x of y" where fewer fitted than
  asked), **Life & scenery** (trees, shrubs, ambient sounds).
- Any **warnings**, and *All details*.

Buttons: **New seed** forges another map with the same settings; **Keep seed** puts
this map's seed in the Objectives & Seed tab; **Discard** throws it away. Earlier maps of the
session stay in the strip below; **&#9664; &#9654;** (or the left and right arrow keys)
page through them.

**Maps** (beside **Forge map**) - forge 1 to 10 maps from the same settings in one go. Several
are made side by side - as many at once as your PC has cores for (half of them) and free memory
for (about 1.5 GB each), so eight maps take a few times as long as one, not eight times
(*Stop* drops the maps not yet started; those under way finish). While they're made, the progress window shows a bar for each map with what it's doing - raising the land, marking farm sites, growing the woods - and says when one is being made again for balance. The first is shown as soon as
it's ready and the rest fill the strip as they come. With **Random spot** each map
comes from its own place; with a seed typed in, map *k* of the run uses seed + *k*, so the
whole set can be made again.

**Map name** - the name shown in the skirmish list. Edit it, or **New name** rolls one in
the language of the map's land (Sindarin for elven lands, Rohirric for Rohan, Black Speech
for Mordor...).

---

## 4. Edit the map

**Edit Map** (or **E**) on the Plan or 3D tab opens the map editor on the map you're looking at - a
map you just forged, or any map you opened with **Load custom map**. It changes this copy of the map
only; nothing goes into the game until you **Install** it (or **Save for later** / **Export**), and the
installed map then has your edits. **Settings -> Enable Interactive Studio Map Editor** turns the
editor off if you'd rather not have it.

**New blank map** (beside Load custom map, or on the empty Forged Maps page) starts from nothing, to
build a map yourself. Give it a name and choose:
- **Size** - Small, Medium, Large or Huge (400, 500, 600 or 720 cells a side, as the War Table's sizes),
  or **Custom**: any width and height from 200 to 900 cells (a cell is 10 game units).
- **Players** - 2 to 8. The fortresses stand on a ring round the middle, each on a level yard with its AI
  farm sites already laid out (the edit log's first step; Undo takes them away). Move, add or remove
  fortresses in the editor.
- **Region** - the ground's textures, taken from what a forged map of that region gets (Rohan's
  grass, Mordor's ash, Harad's sand...), and what the foliage and scenery brushes paint there.
- **Ground** - Flat, Gentle swells or Rolling.

**Create and edit** makes it in a few seconds and opens it in the editor. It's like a loaded custom map
from then on: **Install** puts it into the game.

### Working with the editor

- **2D Plan** / **3D Builder** (top left) - edit on the top-down plan, or straight on the 3D terrain.
  Every tool works in both, with the same checks. Opening the editor from the 3D tab starts in the 3D
  Builder. In 3D, the left button uses the tool; right-drag turns the camera, middle-drag (or Space and
  drag, or WASD) moves it, the wheel zooms, Shift+wheel sizes the brush, and **T** looks straight down.
  **Tool Mode** / **Camera Mode** switches the left button to moving the camera; **RTS**, **Eye**,
  **High** and **Top** are camera angles; **Grid** lays a grid and contour lines over the ground, and the
  drape menu lays the plan's overlays (Clash heatmap, Buildable, Walkable, Elevation, Water depth) onto
  the 3D ground. The box in the corner reads out the ground under the mouse - its position, height,
  slope and any water depth. While you drag a ground brush the 3D ground rises and falls with it; the
  edit itself is made when you let go.
- **Undo** / **Redo** (Ctrl+Z, Ctrl+Y). The **Edit log** on the left lists every edit; **Revert** on one
  takes back just that edit. **Reset** goes back to the map as it was before any edit; **Diff** compares
  the edited map with the original; **Clone** keeps the edited map as a separate map in Forged Maps.
  **Done** (or Esc) closes the editor.
- **Mirror** - make every edit on each player's share at once: *2-Way* (turned half round the
  centre), *N-Way* (round the centre for every player), *Left-Right*, *Top-Bottom* or *Diagonal*.
- **Protect bases** (on by default) - brushes and landform stamps leave the fortresses' building
  yards alone.
- The bar under the map keeps watch as you work: *Bases connected* and how much of each base's yard is
  still buildable, or a warning (a base cut off, a site stranded) with one-click fixes - **Carve Pass**,
  **Add Bridge**, **Fix Stranded** - and the counts of trees and shrubs against the game's limits (only those the game draws from its tree and
  shrub buffers: ferns, grass, flowers and dead snags drawn as full models don't count, and have no limit).
- Plain wheel sizes the brush (Ctrl+wheel zooms the plan; **+**, **-** and **0** too); **[** and **]**
  also size it; **Q** and **E** turn an object or scene before you place it. A green marker means it can
  go there; red says why not.

### The tools

**Objects** tab (gameplay objects and the AI)
- **Select / Drag** - click a fortress, outpost, inn, port, lair, farm site, bridge or scene to see
  it, drag it somewhere else (it's checked before it moves), Q/E to turn it, Delete to remove it.
- **Add gameplay object** - an Outpost, Inn, Signal Fire, Port (it snaps to the nearest shore where a
  ship can land), AI farm site, Fortress, or a creep lair of the kind you pick. A new **Fortress** (up to
  8) gets its yard levelled and its own AI farm sites; select a fortress and click **Remove fortress** to
  take it away (a map keeps at least 2, and the other players are numbered again 1, 2, 3...).
- **Fix Up the Map** - the forge's own repairs, for after your edits. **Fix everything** runs the four
  below as one Undo step, or click one:
  - **Reconnect fortresses** - a fortress that can't reach the others on foot gets a pass cut through the
    ridge in its way, or a ramp across the gorge (across water it needs a bridge or a port, and says so).
  - **Rescue stranded sites** - outposts, inns, signal fires and lairs left in water, on cliffs or on
    ground nobody can reach are moved to the nearest good spot and their pads levelled.
  - **Texture cliffs** - slopes you made too steep to walk that still show grass or dirt get cliff texture.
  - **Tidy scenery** - trees, shrubs and rocks left in water, on cliffs, or on a fortress's yard or a site's
    pad are taken away.

  Texture cliffs and Tidy scenery only look where you edited (and at scenery you added), so they never
  undo what the generator chose: on a map you haven't touched, they find nothing.
  **Regenerate AI farms** lays out every fortress's AI farm sites again on the land as it is now, as many
  per base as you choose (the computer players build farms only on these; useful on custom maps whose
  computer players build too few).
- **Inspect objects** - every other object on the map: trees, rocks, buildings, props, sounds. Click one
  (Shift+click adds more, or drag a box round several, or find them by name) to see its name, position,
  height, angle and size; type new values (or `+20` to add to them) and **Apply** to change them all,
  Delete removes them. **Ctrl+C** copies the selection and **Ctrl+V** pastes it at the mouse - onto
  another map too. Gameplay objects (fortresses, sites, lairs, farms, bridges) are shown but stay with
  Select / Drag, which checks where they go.
- **Waypoints & areas** - named waypoints (one per click, or a *path*: click point after point,
  right-click, then Apply, and they are linked in order), Gollum's skirmish spawn points, and named areas
  (drag a loop round the ground), as Worldbuilder writes them. They are for scripts: skirmish itself reads
  only the players' starts (which stay with their fortresses) and Gollum's spawn points. The card lists
  yours, each with a remove button.

**Sculpt** tab (sculpting and landform stamps)
- **Ground brushes** - *Raise*, *Lower*, *Smooth*, *Flatten*, *Mound*, *Water* (dig down below the
  water), *Block* (make ground impassable) and *Open* (make it passable again).
- **Bridges, ramps, passes and roads** - *Add Bridge*: drag from one bank to the other (or click one bank,
  then the other). The bridge snaps to the shores, picks a bridge that suits the span (or the one you
  choose: Iron Hills, Shire, Rivendell, Lothlórien, woodland timber or Mordor obsidian), and
  the ground at both ends is graded into a ramp that meets the land smoothly; the water under the deck is
  deepened so no one wades underneath, and the shore is left where it was. Across water wider than the
  bridge, the land is built out in natural headlands from both shores to meet it. While you drag, the
  bridge shows green where it can be built and red with the reason where it can't (too wide - up to 1,550
  of open water, banks no more than 1,800 apart - too close to a fortress, or on top of another bridge).
  *Ramp*, *Carve Pass*, *Pinch Choke* (raise crags on both sides of a way), *Carve Ford*, *Deepen* (a
  channel) and *Draw Road* follow a line: drag it, or click point after point and right-click (or
  Enter) when done; then the **Smooth** slider rounds the curve, the points can still be dragged, and
  **Apply** (or Enter, or right-click) makes it.
- **Measure & height** (or **M**) - hover for the ground's height, slope and kind (water and how deep,
  cliff) and its texture. Drag a line (or click one end, then the other) for its length, the walk round
  water and cliffs (or that there is no way round on foot), the rise and the steepest stretch, how long
  soldiers and cavalry take to march it, and its height profile with the water level.
- **Landform stamps** - a hill, plateau, crater, basin, lake, island, dunes, canyon or mountain range,
  stamped where you click (drag to size one; a canyon or range follows a line like a road), and the
  **Fortified pocket** - a ring of high ground with one way in, its walls as thick and its gateway as wide
  as you set (drag to aim the gateway, or turn it with the wheel).

**Foliage** tab (foliage and the eraser)
- **Trees**, **Shrubs & grass**, **Rocks** - paint woods, undergrowth and rocks from the region you
  pick; **Global map frequency** thins or thickens them over the whole map.
- **Erase brush** - takes away only the kinds you tick: trees, shrubs, rocks, props, roads, farm sites or
  bridges.

**Scenes** tab (scenes and single assets)
- **Scene stamper** - set down a whole scene (a farmstead, a camp, a ruin, a battlefield...) of the
  culture you choose.
- **Landmarks & single assets** - search the game's buildings, statues, trees and rocks by name or
  category (tick several kinds at once) and place one; the panel above shows the chosen model in 3D,
  read from your install, to turn and look at before you place it.
- **Walls & fences** - drag a line (or click corner after corner and right-click) to build one of the
  game's walls (Men of the West, Dwarven, Elven, Dol Guldur: segments end to end, a tower at every
  corner, and a gate in the longest stretch if you tick **Gate**) or any of its fences, barricades and
  hedges, laid end to end. Pieces that would stand in water or on a cliff are left out (the message says
  how many); a line through a fortress's yard, a site, lair or farm, or one that would close a fortress
  off from the others, isn't built.
- **Ambient sound** - the **Sound bed** is the background sound over the whole map (or none); **Place
  Sound** puts down one of the game's point sounds (water, birds, wind, creatures, villages...) where you
  click, heard as far as the slider says (or the game's own distance). While placing, the plan shows the
  map's point sounds and their ranges; Inspect objects moves or removes them.

**World** tab (water, weather, light and moving land)
- **Move island** - pick up an island and set it down elsewhere, its ports with it.
- **Sun & light** - a preset (dawn, morning, noon, afternoon, dusk, night) or the sun's bearing and
  height and the colours of the sunlight and the shade. The 3D view shows it at once; **Apply** writes it
  into the map, **Revert preview** goes back to the map's own light.
- **Lake / pond** - drag a loop on higher ground and it becomes a lake with its own water: a shallow
  shore and a deep middle that armies go round, as in the game. **Depth** sets how deep; the water
  height is found from the ground round it unless you type one. It isn't made over fortresses, sites,
  lairs or farms, or where it would sit at the level of the map's own water.
- **Paint ground texture** - any of the game's ground textures (search them, or pick one already on the
  map, or **Pick from map** with the eyedropper), painted under the brush with a natural or hard edge;
  **Only over** (with its own **Pick**) paints over one texture only. Steep cliffs keep their cliff texture. A map holds up to 34
  textures.
- **Underground cavern sculptor** (underground maps) - carve a hall or tunnel, fill rock back in, carve a
  chasm, or move a room.
- **Biome paint** - repaint the ground in another region's look, under the brush or over the whole map
  (**Global reskin**, which restyles the houses, statues, fences and roads to the new region too).
- **Water level** - raise or lower the water over the whole map (flood or drain it).
- **Atmosphere & sky** - change the weather and light.
- **16-bit heightmap** - **Export .png** saves the ground's heights as a picture for another program;
  **Import .png** brings an edited one back.

### Game engine view

**Engine view** (on the 3D tab, in the bar above the picture) shows the map as the game engine itself
draws it (OpenBFME's engine - see *Game view* above), live: the 3D camera moves it, and in the editor
every tool works over it as in the 3D Builder. The first time it starts the engine and builds the map
(up to a minute); after an edit the engine builds the map again (about 10 seconds) while the plain 3D view
shows the edit. Click it again to go back to the plain 3D view; the choice is remembered. Without the
engine on your PC, the button reads **Get the game engine view** with its size: it downloads the engine
(about 100 MB) from Map Forge's own release on GitHub, checks it against the size and fingerprint built
into the app, and installs it for your Windows user (in `%LOCALAPPDATA%\BFME2MapCompanion\engine`;
uninstalling Map Forge removes it, and it never touches the game). Clicking the button while it
downloads cancels. An engine from an older Map Forge says **Update the game engine view**.

**Display** (beside Engine view, while it's on) chooses what the engine view draws: **Shadows**,
**Grass & ground cover**, **Weather** (fog, rain and snow), **Cloud shadows**, **Objects**, **Water**,
**Roads** and **Starting positions**, and its **Quality** (Very Low to Ultra High). Shadows, grass,
weather and cloud shadows start on at High, as the game draws the map; lower the Quality or switch
shadows and grass off if the engine view is slow on your PC. The choices are remembered.

**Test** (beside Display) runs the map as a game in the engine, so you can see how armies move on it
without starting BFME2. Each player gets a small test army in front of their fortress (Gondor and Rohan
for players 1, 3, 5, 7; Mordor for 2, 4, 6, 8), each on their own side; the armies are only in the test's
copy of the map, never in your map. Left click a unit or drag a box to select (Shift adds), right click the ground to move there or an enemy to attack
it (Shift+right click adds a waypoint), **X** stops them and **Esc** lets go. The engine's panel in the
corner pauses the game, changes its speed and shows the **Paths** the units' AI follows (orange while
it waits for the pathfinder, red when it's blocked). The middle mouse button and the wheel still move the
camera. The first test of a map, or after an edit, starts the engine again with the map packed for the
game (20 seconds to a minute). **End test** goes back; an edit also ends it.

**Battles** (a tab under the map's name in Forged Maps) lets computer players fight whole games on the map.
Set it up first:
- **Faction of each start:** Men of the West, Elves, Dwarves, Isengard, Mordor or Goblins; **Random**; or
  **Automatic**.
- **Team of each start:** Team 1 to 4, or No team (everyone for themselves). It starts with the teams the
  map was forged for; **Reset** puts those back.
- **Computer players** (Easy, Medium, Hard or **Brutal**) and the **starting cash** (1,000, as in the game's lobby, unless you change it).

Then choose how to see it:
- **Watch battle** runs one game live in the 3D view, at 1x, 4x, 10x or 20x. 20x is reached with two
  players; with six or more it runs about half that on a typical PC. The scoreboard shows the game time, how
  many have fallen, and each side's strength (its units and buildings), with **defeated** when a side is
  wiped out. **End** goes back to the map. Automatic factions take turns here. The same battle starts from
  **AI battle** beside Test.
- **Get report** fights 1, 3 or 5 battles in the background, with no picture, and tells you what came of them;
  three battles of up to 20 minutes take a few minutes, longer with more players. Everyone on Automatic
  plays the same faction, another in each battle, so the differences come from the map.

The report has:
- **How each start did:** its income against the average, units lost, when it took its first outpost, inn,
  signal fire or shipwright, and whether its fortress fell. Hover a row to find the start on the Plan.
- **Every capturable site:** when it was first taken, who held it, how often it changed hands, or that no
  one took it.
- **Show the fighting on the Plan:** a red glow where units fell, brightest where most did.

Both need the game engine view installed. Battles run on a copy; your map is not changed. Battles and Test
play by your own game's rules (BFME2 1.09 on a patched install), read from your install, but the engine
is OpenBFME, a rebuild of the game's, and the players are computers: they don't scout or trade ground
as people do, and two battles on one map can go very differently. Take it as a hint, not as proof. After an
edit the page says the report is out of date.

**Engine snapshot** (in the same bar, beside Whole map, Go to base and Full
window) takes a still picture of the map as the game engine itself draws
it (OpenBFME's engine - see *Game view* above) from exactly where your 3D camera stands, with your edits.
The first picture since Map Forge started takes a while (the engine starts and builds the map, under a
minute). After that the engine stays open in the background: another angle comes in about a second, and
after an edit or on another map the map is built again first (about 10-20 seconds). The picture opens
beside the 3D view to compare, and **Snapshots** keeps every one you've taken of this map. Left unused for
ten minutes, the engine closes to free your graphics card's memory, and it closes with Map Forge. When the engine isn't set up on your PC, the button says what's
needed instead.

---

## Installing and playing

- **Install into BFME2** copies the map into your Maps folder
  (`%APPDATA%\My Battle for Middle-earth II Files\Maps`, or the folder set in Settings).
  It shows up in the skirmish map list the next time the game scans its maps (opening the
  skirmish lobby).
- **Install & launch** also starts the game.
- **Save for later** keeps the map in Map Forge's own store instead (*Stored on PC* in the Map
  Library): not in the game's list until you activate it there.

Each map is a folder holding the `.map` (compressed, like the stock maps), its lobby
preview `.tga` and a `map.ini` (weather and water settings).

---

## Playing online with friends

BFME2 can send a map to the other players when the game starts, but its map transfer is
fragile: it often stalls for the player in the slot directly under the host, typically
stuck on `map.ini`. The reliable way:

1. Press **Export** on the result and choose where to save the `.zip` of the map folder (the app
   offers your Downloads folder and tells you where it went, with *Show in folder*)
   with a short README.
2. Send it to everyone. Each player installs it with **Map Library -> Import .zip(s)**
   (if they have Map Forge), or unzips it into their Maps folder (paste `%APPDATA%`
   into the Explorer address bar, then `My Battle for Middle-earth II Files\Maps`).
3. Host as usual - everyone already has the map, so nothing needs transferring.

If you do rely on the game's transfer: put a CPU (or close the slot) directly under the
host, and have friends join in the slots below it.

Every player must have the *same* copy: if you regenerate or rename a map, send it again.

---

## Map Library

The **Map Library** room holds every custom map you have - the ones in the game and the ones Map
Forge keeps stored away - made with Map Forge or not, each with its minimap drawing.

- **In Game** maps are in your BFME2 Maps folder and show in the skirmish list. **Stored on PC** maps are
  kept in Map Forge's own folder, out of the game's list until you want them. Each map's switch moves it
  between the two (**Activate** / **Deactivate**), so you can keep the game's list short without
  deleting anything. Filter by *All / In Game / Stored on PC*, by *Map Forge / Other*, search by name,
  and sort by newest, name or oldest.
- Click a map to see it: its players and size, and the settings you can change -
  - **Camera zoom-out height** - how far the camera zooms out in game (650 is what the community maps
    use);
  - **Falling weather** - none, light rain or snow. The light a map was forged with (a rainy map's
    dimmer light, say) stays as it is: to change that, forge it again.
  **Save changes** writes them into the map. If you play it online, send it to your friends again -
  everyone needs the same copy. From there too: **Rename** (the map's folder, its file and the name the
  lobby shows all change together - the game finds a map by them), **Inspect & edit** (opens it in
  Forged Maps, with the [map editor](#4-edit-the-map)), export it as a .zip, or delete it.
- **Load into War Table** - maps made with Map Forge remember how they were made. This puts all of it
  back into the War Table (the spot, players, every setting and the seed): **Forge map** then makes the
  same map again (also one the forge had to try again for balance: its seed is the one the
  forge started from), or clear the seed (Objectives & Seed tab) for a new one like it. It works on a map
  a friend made and sent you, too. Maps made by older versions that didn't yet record them, or with other tools, have no settings to
  load.
- **Import .zip(s)** (or drop .zip files anywhere on the room) - installs maps a friend sent you: a single
  map, or a pack of many (as Export makes). Only map files are taken (the `.map`, `map.ini`, its
  pictures), and only into each map's own folder; nothing is installed from a zip unless all of it checks
  out, and a map already installed is only replaced if you say so.
- **Multi-select** - tick several maps (or **Select all**), then activate or deactivate them, add them to
  or take them out of a group, add or remove a **lobby prefix** (type one such as `[MF] ` and put it in
  front of every picked map's name - maps that have it already are left alone - so your maps sort
  together in the lobby), **Export selected as one .zip**, or **Delete selected**.
- **Groups** - make your own collections (**+ New**, with a name and a colour) and drag maps onto them
  (hold Ctrl to keep a map in both groups). A group can **Activate all** its maps, **Deactivate all**,
  **Solo in game** (activate this group and deactivate every map outside it - say, just your 2v2 maps
  for tonight), give all its maps a lobby prefix (**Edit & prefix**), **Export .zip**, or be deleted (the
  group only, or its maps too).
- **Trash** - a deleted map goes to Map Forge's own trash (never the game's folder), after asking. The
  **Trash Vault** brings any of them back for 30 days, or deletes them for good.

Renamed or re-prefixed a map you play online? Everyone needs the same copy - export it again.

---

## Updates

When the app starts it asks GitHub, in the background, whether a newer version of Map
Forge has been released. That is a single anonymous request for the latest release:
nothing about you, your PC or your maps is sent. It needs an internet connection; without
one (or if GitHub can't be reached) the app simply carries on and says nothing.

If there is a newer version, a slim bar appears at the top: **What's new** opens the
release page, **Update now** downloads the new installer, checks it is the published file,
installs it and restarts Map Forge. Your settings and maps are kept. (Run from a source
checkout instead of the installed app, the bar only links to the release.)

Nothing is installed unless you click **Update now**: close the bar (**x**) or ignore it and
you keep the version you have; it is offered again next time you start Map Forge. If you'd
rather not be asked, tick **Settings -> Install updates automatically** (off by default): the
update then starts by itself after a short countdown - press **Cancel** in the bar to skip it
this time. A map that is being forged is finished first.

When Map Forge starts again after an update, a **What's new** window shows that release's notes (taken
from the same release Map Forge already asked GitHub about); close it and it isn't shown again. Click the
version number beside the title at any time to see the notes of the latest release.

---

## Settings

**Settings** (top right):

- **Game folder** - the folder with `lotrbfme2.exe`.
- **Maps folder** - where active maps are installed (the game's own Maps folder unless you change it).
- **Interface scale** - how large text, buttons and panels are drawn. *Auto* suits the screen (1080p,
  1440p, 4K); or pick 90% to 200%. Ctrl and + / - / 0 change it too.
- **Default camera height** - the camera zoom-out height new maps get (community maps use 650, stock
  maps 300).
- **Install updates automatically** - see [Updates](#updates).
- **Enable Interactive Studio Map Editor** - shows the **Edit Map** button (on by default).

**?** beside Settings lists the keyboard shortcuts.

---

## Troubleshooting

| Problem | What to do |
|---|---|
| The app can't find the game | Settings (top right) -> Game folder: the folder with `lotrbfme2.exe`. |
| A new map isn't in the skirmish list | Open the skirmish lobby again (the game rescans then), and check Settings -> Maps folder points where your game looks. |
| A friend gets stuck loading the map online | Use **Export** (above); make sure both of you have the same copy. |
| "Placed 4 of 6 creep lairs" or "2 of 3" on features | The map ran out of suitable ground - try a larger map size, fewer players, or less water. |
| "Map size raised" | The chosen size was too small for that many bases and their farms. |
| Anything else | `%LOCALAPPDATA%\BFME2MapCompanion\companion.log` has the details. |

---

## Credits and licences

Map Forge is built on other people's open-source work:

- **[bfme2-map-studio](https://github.com/NotNBR/bfme2-map-studio)** by NotNBR (GPL-3.0): the map toolkit
  underneath Map Forge. It writes the maps, reads the game's data, draws the War of the Ring board and the
  renders, and its Godot viewer draws the game engine view.
- **[OpenBFME](https://github.com/Open-BFME/openbfme-godot)** by the Open-BFME project (GPL-3.0 with
  Electronic Arts' additional terms): The Rise of the Witch-king rebuilt in Godot. This is the engine of the
  **Game engine view**: the installer's optional download, built from
  [NotNBR's fork](https://github.com/NotNBR/openbfme-godot). The toolkit was also built with help from
  Open-BFME's [Open-BFME-2](https://github.com/Open-BFME/Open-BFME-2) (now
  [BFME2-Rebuild](https://github.com/Open-BFME/BFME2-Rebuild)).
- **[Godot Engine](https://godotengine.org)** (MIT): runs OpenBFME.
- **[three.js](https://threejs.org)** (MIT): the 3D view.
- Python libraries: FastAPI, Uvicorn, Pydantic, Jinja2, pywebview, NumPy, Pillow, Shapely, PyYAML and
  Python-Markdown, packed by PyInstaller.

Map Forge itself is GPL-3.0; its source is at <https://github.com/tylerb96/bfme2-map-forge>. Its install
folder holds `LICENSE` and `CREDITS.md`. The engine's folder (`engine` in the install folder) holds the
licences and notices of OpenBFME, Godot and the code built into them, and a `CREDITS.txt` with where the
exact source of that build is kept.

Neither Map Forge nor OpenBFME is made by, affiliated with or endorsed by Electronic Arts. The Battle for
Middle-earth II, The Rise of the Witch-king and The Lord of the Rings are trademarks of their respective
owners.
