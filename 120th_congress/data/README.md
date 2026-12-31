# Congressional party division tables

These files contain table rows collected from the three public government pages below on 2026-12-30. Each `.parquet` file uses Zstandard-compressed Parquet for compact, columnar reads.

## Files

- `house_party_government.parquet` — House majority, Senate majority, presidency, and unified/divided party government, from the 35th Congress onward.
- `house_party_divisions.parquet` — House seat counts by party or faction, plus total House seats and delegate/resident commissioner counts, from the 1st Congress onward.
- `senate_party_divisions.parquet` — Senate party division at each Congress start and the displayed session/date snapshots throughout each Congress.

## Row format

Each CSV row corresponds to one source HTML table row. `table_index` and `row_index` preserve its position on the source page. `row_kind` is `header` when every source cell was a table header cell, otherwise `data`. `cell_count` gives the number of cells. `cell_1` through `cell_8` provide the cell values in order, and `raw_cells` stores the complete ordered row as a JSON array. Header rows are retained because party/faction column names change over time. The data is kept close to the source presentation rather than harmonized into modern party categories.

Text is the visible cell text with whitespace normalized; footnote markers remain attached to the relevant text. These files contain the page tables, not a reconstruction of member-level affiliations or roll-call disagreements. Where the Senate page displays session-by-session changes, those snapshots are included.

## Sources and attribution

1. U.S. House of Representatives, Office of the Historian, *Party Government Since 1857*: <https://history.house.gov/Institution/Presidents-Coinciding/Party-Government/>. The page describes unified government as the President's party holding majorities in both chambers.
2. U.S. House of Representatives, Office of the Historian, *Party Divisions of the House of Representatives, 1789 to Present*: <https://history.house.gov/Institution/Party-Divisions/Party-Divisions/>. The page says its figures reflect initial election results for each Congress and exclude later membership changes. Delegate and resident commissioner counts are shown separately because those members do not vote on the House floor.
3. U.S. Senate, *Party Division*: <https://www.senate.gov/about/parties-leadership/party-division.htm>. The page presents party balance at the start of each Congress and throughout each Congress as the ratios changed. It notes that short vacancies (one month or less) are not specifically shown and that some third-party senators caucus with a major party.

The source pages retain their own historical party/faction labels and counting conventions. Please cite the relevant government page when reusing the data.
