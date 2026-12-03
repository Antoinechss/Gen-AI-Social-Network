# Topic-dedup threshold with bge-small (issue #149, 2026-12-03)

Made by `uv run python -m tests.topic_threshold.measure` on the pairs in `pairs.toml`,
with the pinned local model. This table was made with the old default, 0.85.

## Choice: 0.82
The rule (owner): wrongly block as few distinct ideas as possible, while catching
rewordings. 0.82 is the lowest threshold in steps of 0.01 that blocks no distinct pair.

| Threshold | Distinct wrongly blocked | Rewordings caught |
|---|---|---|
| 0.85 (before) | 0/35 | 13/35 |
| **0.82** | **0/35** | **17/35** |
| 0.80 | 1/35 | 23/35 |
| 0.78 | 2/35 | 25/35 |

## What these numbers don't show
- Even at 0.82 about half of the rewordings get through, and the two classes overlap
  (distinct up to 0.816, rewordings down to 0.647): no threshold separates them. Dedup
  catches close repeats only; the review of every post is what catches the rest.
- The margin above the highest distinct pair is small (0.004).
- `TopicDedup` only runs for faceless personas. The imported personas are all embodied:
  their ideas are real, but the check doesn't run for them. The only faceless pairs are
  the seed persona `fact_orbit`'s; they and `mira_moss`'s (embodied) are short written
  labels. On those 10 distinct and 10 rewording pairs, 0.80 would block no distinct one
  and miss 2 rewordings.
- Rewordings and most extra topics were written for the check, not recorded from runs.
  Measure again with the new faceless personas' real topics.

## Full output
| Pairs | Count | Lowest | Median | Highest |
|---|---|---|---|---|
| distinct, all | 35 | 0.450 | 0.670 | 0.816 |
| reworded, all | 35 | 0.647 | 0.819 | 0.961 |
| distinct, idea | 25 | 0.450 | 0.597 | 0.816 |
| reworded, idea | 25 | 0.647 | 0.812 | 0.931 |
| distinct, label | 10 | 0.614 | 0.681 | 0.778 |
| reworded, label | 10 | 0.676 | 0.882 | 0.961 |

| Threshold | Distinct wrongly blocked | Rewordings missed |
|---|---|---|
| 0.70 | 12/35 | 3/35 |
| 0.71 | 12/35 | 3/35 |
| 0.72 | 11/35 | 4/35 |
| 0.73 | 9/35 | 4/35 |
| 0.74 | 8/35 | 6/35 |
| 0.75 | 8/35 | 6/35 |
| 0.76 | 7/35 | 7/35 |
| 0.77 | 6/35 | 10/35 |
| 0.78 | 2/35 | 10/35 |
| 0.79 | 2/35 | 11/35 |
| 0.80 | 1/35 | 12/35 |
| 0.81 | 1/35 | 14/35 |
| 0.82 | 0/35 | 18/35 |
| 0.83 | 0/35 | 19/35 |
| 0.84 | 0/35 | 22/35 |
| 0.85 | 0/35 | 22/35 |
| 0.86 | 0/35 | 23/35 |
| 0.87 | 0/35 | 24/35 |
| 0.88 | 0/35 | 26/35 |
| 0.89 | 0/35 | 26/35 |
| 0.90 | 0/35 | 29/35 |
| 0.91 | 0/35 | 30/35 |
| 0.92 | 0/35 | 32/35 |
| 0.93 | 0/35 | 32/35 |
| 0.94 | 0/35 | 34/35 |
| 0.95 | 0/35 | 34/35 |

| Kind | Persona | Score | Topics |
|---|---|---|---|
| distinct | noah_mensah | 0.816 | His routine on the morning of a match. / How he recovers the day after a match. |
| distinct | livia_explores | 0.798 | Getting ready to leave on her first solo trip. / Letting her followers pick her first destination. |
| distinct | livia_explores | 0.780 | Getting ready to leave on her first solo trip. / Her first hours alone somewhere new. |
| distinct | mira_moss | 0.778 | propagating pothos cuttings / propagating succulents from leaves |
| distinct | noah_mensah | 0.774 | A day in his life during pre-season. / His routine on the morning of a match. |
| distinct | mira_moss | 0.773 | watering plants in winter / fertilising plants in spring |
| distinct | livia_explores | 0.764 | Her first hours alone somewhere new. / Her first night in a shared hostel dorm. |
| distinct | mike_bali_surf | 0.750 | The van's first breakdown. / Sleeping in the van during the first big tropical storm. |
| distinct | freddy_onset | 0.731 | Getting fired on his first day of a big-budget shoot. / Landing a new job the next morning on a totally different kind of shoot. |
| distinct | noah_mensah | 0.729 | A day in his life during pre-season. / The first time he starts a game on the bench. |
| distinct | fact_orbit | 0.724 | water ice on the Moon / water on ancient Mars |
| distinct | fact_orbit | 0.712 | the James Webb telescope's first images / how the Hubble telescope was repaired in orbit |
| distinct | freddy_onset | 0.697 | Showing how a simple movie trick is done on set. / Showing how fake rain is made for a night scene. |
| distinct | livia_explores | 0.690 | Letting her followers pick her first destination. / Her first hours alone somewhere new. |
| distinct | mira_moss | 0.686 | getting rid of fungus gnats / treating spider mites |
| distinct | fact_orbit | 0.677 | the Voyager probes leaving the solar system / the New Horizons flyby of Pluto |
| distinct | mira_moss | 0.674 | low-light plants for a bathroom / plants that are safe for cats |
| distinct | mike_bali_surf | 0.670 | His first surf session on an unknown beach. / Repairing a snapped surfboard fin with what he finds in the village. |
| distinct | fact_orbit | 0.667 | why Venus spins backwards / how long a day lasts on Venus |
| distinct | mira_moss | 0.648 | repotting a root-bound monstera / why monstera leaves turn yellow |
| distinct | freddy_onset | 0.624 | Getting fired on his first day of a big-budget shoot. / Surviving a twelve-hour night shoot on cold coffee. |
| distinct | fact_orbit | 0.614 | Saturn's rings / Jupiter's Great Red Spot |
| distinct | marcus_lim | 0.597 | A first evening in his still-empty Milan apartment. / Choosing his first piece of furniture at a Milan antique market. |
| distinct | freddy_onset | 0.593 | Landing a new job the next morning on a totally different kind of shoot. / Showing how a simple movie trick is done on set. |
| distinct | freddy_onset | 0.587 | Getting fired on his first day of a big-budget shoot. / Showing how a simple movie trick is done on set. |
| distinct | marcus_lim | 0.581 | A first evening in his still-empty Milan apartment. / His first faux pas at an old-money European event. |
| distinct | mike_bali_surf | 0.567 | His first surf session on an unknown beach. / The van's first breakdown. |
| distinct | livia_explores | 0.548 | Getting ready to leave on her first solo trip. / Missing her first train because she read the board wrong. |
| distinct | noah_mensah | 0.548 | His routine on the morning of a match. / Answering followers' questions about becoming a pro. |
| distinct | noah_mensah | 0.509 | A day in his life during pre-season. / Answering followers' questions about becoming a pro. |
| distinct | marcus_lim | 0.505 | His first faux pas at an old-money European event. / Learning how to order wine from a sommelier without bluffing. |
| distinct | marcus_lim | 0.500 | His first faux pas at an old-money European event. / Missing a Singapore dish and trying to find it in Europe. |
| distinct | mike_bali_surf | 0.489 | Arriving in Bali with his camper van, no real plan and his idol's old magazine article. / The van's first breakdown. |
| distinct | mike_bali_surf | 0.458 | Arriving in Bali with his camper van, no real plan and his idol's old magazine article. / His first surf session on an unknown beach. |
| distinct | marcus_lim | 0.450 | A first evening in his still-empty Milan apartment. / Missing a Singapore dish and trying to find it in Europe. |
| reworded | mira_moss | 0.961 | low-light plants for a bathroom / bathroom plants that cope with little light |
| reworded | fact_orbit | 0.938 | why Venus spins backwards / the reason Venus rotates in reverse |
| reworded | marcus_lim | 0.931 | Choosing his first piece of furniture at a Milan antique market. / He picks out an antique, his first furniture, at a market in Milan. |
| reworded | fact_orbit | 0.915 | Saturn's rings / the ring system around Saturn |
| reworded | freddy_onset | 0.914 | Surviving a twelve-hour night shoot on cold coffee. / Getting through an all-night, twelve-hour shoot with only cold coffee. |
| reworded | mira_moss | 0.904 | propagating pothos cuttings / how to grow new pothos from cuttings |
| reworded | noah_mensah | 0.900 | A day in his life during pre-season. / What a typical pre-season day looks like for him. |
| reworded | fact_orbit | 0.896 | water ice on the Moon / frozen water found on the lunar surface |
| reworded | noah_mensah | 0.894 | How he recovers the day after a match. / His post-game recovery routine the next day. |
| reworded | freddy_onset | 0.875 | Showing how fake rain is made for a night scene. / How the crew creates artificial rain when filming at night. |
| reworded | livia_explores | 0.874 | Missing her first train because she read the board wrong. / She misreads the departure board and her first train leaves without her. |
| reworded | mira_moss | 0.868 | watering plants in winter / how often to water houseplants in the cold months |
| reworded | mike_bali_surf | 0.856 | Repairing a snapped surfboard fin with what he finds in the village. / Fixing a broken fin on his board using local materials. |
| reworded | freddy_onset | 0.839 | Showing how a simple movie trick is done on set. / A behind-the-scenes look at an easy film effect. |
| reworded | mike_bali_surf | 0.837 | Arriving in Bali with his camper van, no real plan and his idol's old magazine article. / He rolls into Bali in his van with nothing planned, just an old article by his hero. |
| reworded | marcus_lim | 0.836 | A first evening in his still-empty Milan apartment. / His opening night in a Milan flat that has no furniture yet. |
| reworded | livia_explores | 0.824 | Getting ready to leave on her first solo trip. / Packing and preparing before travelling alone for the first time. |
| reworded | livia_explores | 0.819 | Her first night in a shared hostel dorm. / Sleeping in a hostel room with strangers for the very first time. |
| reworded | livia_explores | 0.812 | Letting her followers pick her first destination. / Her audience votes on where she goes first. |
| reworded | noah_mensah | 0.811 | Answering followers' questions about becoming a pro. / A Q and A with fans on how to turn professional. |
| reworded | livia_explores | 0.810 | Her first hours alone somewhere new. / What the first moments by herself in an unfamiliar place are like. |
| reworded | mira_moss | 0.802 | repotting a root-bound monstera / moving a monstera with crowded roots into a bigger pot |
| reworded | fact_orbit | 0.802 | the Voyager probes leaving the solar system / Voyager spacecraft reaching interstellar space |
| reworded | mike_bali_surf | 0.790 | His first surf session on an unknown beach. / Paddling out for the first time at a beach nobody told him about. |
| reworded | marcus_lim | 0.783 | Learning how to order wine from a sommelier without bluffing. / How to talk to a wine waiter honestly when you do not know much. |
| reworded | freddy_onset | 0.768 | Getting fired on his first day of a big-budget shoot. / He loses his job on day one of a huge film production. |
| reworded | noah_mensah | 0.766 | His routine on the morning of a match. / How he spends the hours after waking up on game day. |
| reworded | marcus_lim | 0.765 | His first faux pas at an old-money European event. / The first social blunder he makes among European aristocrats. |
| reworded | mike_bali_surf | 0.757 | Sleeping in the van during the first big tropical storm. / Riding out his first heavy monsoon storm inside the camper. |
| reworded | mike_bali_surf | 0.736 | The van's first breakdown. / His camper breaks down for the first time. |
| reworded | freddy_onset | 0.733 | Landing a new job the next morning on a totally different kind of shoot. / The following day he gets hired again, on a completely different type of production. |
| reworded | mira_moss | 0.715 | getting rid of fungus gnats / how to kill the little flies in plant soil |
| reworded | marcus_lim | 0.690 | Missing a Singapore dish and trying to find it in Europe. / Homesick for food from Singapore, he hunts for it on this continent. |
| reworded | fact_orbit | 0.676 | the James Webb telescope's first images / the debut pictures from JWST |
| reworded | noah_mensah | 0.647 | The first time he starts a game on the bench. / Being named a substitute for the first time. |
