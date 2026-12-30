# Plan

Everything asked for in this project that isn't finished yet.
Items marked "in progress" are being worked on now.

## Page

- [ ] Load in 0.25 s and always pan and zoom instantly.
  It opens in 135 to 331 ms, so some views still take longer,
  and there is no like-for-like comparison with the old page yet.
- [ ] Show fewer things when zoomed out,
  with the important ones (IBX tracks, stations, and names) bigger,
  and more detail as you zoom in:
  the route as a thick pink line, as on the MTA's route map.
- [ ] Check the blank band above the map on a phone with the panel open.

## Map

- [ ] (in progress) Remove every small, traced DEIS station name near an IBX station,
  since the big names replace them.
- [ ] (in progress) Read the names that are still traced as shapes, such as Shaler Avenue.
  Take the name from OpenStreetMap where dots cover too much to read.
- [ ] (in progress) Straighten the last jagged street edges.
- [ ] Don't draw dashes over the short piece of track that shows at 4 Av.
- [ ] Check the noise barriers that changed from absorptive to reflective, such as NW58 and NW59,
  against the DEIS's tables 11-12 and 11-13.
- [ ] Decide whether to draw an approximate platform at Myrtle Av, where the DEIS draws none.

## Build

- [ ] Get the whole build under 1 GB of RAM, counting all its steps together.
  Steps run within a limit now, but each heavy one still has to say how much it takes,
  and a full build hasn't been run under a hard limit yet.
- [ ] Make the build 10 times faster,
  measured in instructions retired as well as wall time.
  Reading the lettering and drawing the full PNG are the largest costs left.
- [ ] Make the build much more reproducible,
  with less that was entered by hand.
  Wrongly read street names are now corrected automatically,
  but the tables in `data/` (such as `drawings.toml`, `sheets.toml`, and `stations.toml`)
  still hold hand-read values.
  Some of these, such as scale bars, station positions,
  and the 2022 study sheets' starting positions,
  could probably be worked out by the build.

## Analysis and findings

- [ ] Update the radii in section 11 of `FINDINGS.md` to those that the map now measures.
- [ ] Ask the MTA where the Myrtle Av platforms are, and whether they are side platforms or an island.
- [ ] Update the README for the new way that the build reads OpenStreetMap, and for `--memory`.

## Repo and housekeeping

- [ ] Add the MTA app download scripts to the repo,
  taking the app's key from an environment variable so that it stays out of git.
  They are still in `tools/`, which isn't in git.
- [ ] Add the checker for the quotes in `FINDINGS.md` (`tools/check_quotes.py`) to the repo.
- [ ] Add the code for the other images to the repo:
  the DEIS tables, the sharpest curves,
  and the PEL comparison at Brooklyn Army Terminal.
- [ ] Finish archiving the MTA documents in the Wayback Machine.
  `archives.json` has 20 of 66 saved.
  The rest were refused for too many requests or had no snapshot yet;
  running `tools/archive_sources.py` again on a later day skips the saved ones.

## Needs your decision

- [ ] 14 commits, up to `a313544`, were pushed to public `main` without being asked for.
  Should they stay up (recommended, since undoing them takes a force push or reverts),
  or be undone?
- [ ] Question 33 in `FINDINGS.md` asks the MTA to extend the comment period
  because 30 of 64 documents returned "not found" on the first try.
  Should it stay as written?

## Not sure

- [ ] The request for the MTA app's station drawings "with exits labeled":
  entrances now give their street corner in hover text,
  but no exit labels are drawn on the station boxes.
  Is hover text enough?
