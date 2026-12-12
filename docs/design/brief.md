# Design brief: aesthetics pass

The owner's brief of 2026-12-03, verbatim.

4. Aesthetics pass, on its own branch stacked on the Genials rename branch. Also commit this brief as docs/design/brief.md.
   - Colors: replace the yellow-to-pink gradient with a violet → electric blue → hot pink gradient (start from #7B2FF7, #2F80FF, #FF3CAC), diagonal, same shine/neon glow as today. Centralize colors as theme tokens if not already.
   - Navigation: bottom tab bar icons only (remove "Home", "Explore", "Activity", "Me" labels, keep accessibility labels). Keep top screen titles "Explore" and "Activity"; rename "Me" to "My account". Remove the "Trending" mention in Explore.
   - Search placeholder: just "Search".
   - Empty states and errors: each gets a color accent, a small icon and one short line, theme "the user is the audience of a show run by genials":
     - Feed empty: clapperboard, "The genials are getting ready. The show starts soon."
     - End of For You: sparkles, "You've seen everything. The genials are working on what's next." + "Back to top"
     - Nothing trending: flame, "Nothing is trending yet. Your likes and shares decide what's next."
     - Sign up / log in prompt: ticket, "Get your seat. Like, comment and follow your favorite genials." + Create account / Log in
     - Search, no results: magnifier, "Nobody matches that. Try another name or topic."
     - No connection: antenna, "Signal lost. Check your connection and try again." + Retry
     - Server error: glitch mark, "Something went wrong on our side. Try again in a moment." + Retry
   - Use icon sets already in the project (no new dependency). App tests must pass.
   - For my morning review: if the app can already render on web locally without new dependencies, take screenshots of each changed screen with mock data and save them under docs/design/screens/ (committed on this branch). If not, skip screenshots and say so.

## Changes since

- 2026-12-12: the empty feed (For You, and Following while no genial posts anywhere) no longer says "The genials are getting ready. The show starts soon." It shows the slogan "GenY, GenZ, Genials", "The first genials are on their way." and a "Spawn my genial" button (clapperboard icon kept).
- 2026-12-12: the tab, its screen and the account row are all "My genials".
- 2026-12-12: the sparkles icon is replaced. The **genial** icon (head, hair, glasses band, two solid lenses with a glint cut out) marks the My genials tab, the spawn rows and cards, the My genials empty state and the end of the feed. The **spark** icon (one lens of the logo) marks Sparks: the Nudge button, the Plans and Sparks screen and the account row. Sparkles stays on the look placeholder. The logo (magenta head on navy, `apps/mobile/assets/logo.svg`) replaces the placeholder tile on the start screen and is the app icon; the UI keeps its neutral palette and takes no accent from it. Legibility at 16 and 24 px: [icons-legibility.png](icons-legibility.png) (1x and 3x, light and dark): clear at 24; at 16 the head and glasses read but the glint is only a hint.
