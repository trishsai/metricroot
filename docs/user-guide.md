# User guide

Metricroot compares two versions of one table. It shows which records account for the change in a total. It does not say why the records changed.

## Try the sample

On first launch Metricroot opens a sample: two weekly order exports from Fernhill Supply, a made-up wholesaler. To open it again, use **File**, **Open Sample**, or click **Open the sample instead** on the setup page.

The sample goes from 45,578.10 to 45,924.40, a change of +346.30. It reads **Read with care**. One order number appears twice in the later file.

Click **Compare your files** to start your own comparison.

## Before you start

You need two files that are versions of the same table, with:

- one column, or a set of columns, that identifies each record, such as an order number
- the number that changed, unless you only want to count records

Column names can differ between the two files.

## Add your files

1. Click **New comparison**.
2. Put the older version in **Earlier file** and the newer one in **Later file**. Drag a file onto the card, or click **Choose file**.

Each card shows the number of rows and columns, the format and the size. **Show first rows** previews the data. **Replace** picks another file. **Swap files** turns the two around.

If an Excel workbook has more than one sheet, choose the sheet on its card. Metricroot starts with the first visible sheet. Hidden and filtered rows are included.

If there are title lines above the column names, Metricroot skips them and says so.

## Check the column pairs

Under **Columns**, each line is a column in the earlier file and its partner in the later file. Check that each pair means the same thing.

- To change a partner, use the list under **Later**. Choose **Not in later file** to leave the column out.
- **Matched by likeness. Check this pair.** means the names differ and Metricroot guessed.
- With more than 14 columns, a **Find a column** box appears.

Columns that exist in only one file are not compared.

## Match on, Measure and Group by

Metricroot ticks what it can work out from the data. Check the ticks.

**Match on** is the key. It says which row in the later file is the same record as a row in the earlier file. Tick more than one column if it takes several, for example country and year. Keys are compared as text, with spaces at the ends removed. Capitals matter, and `00123` is not the same as `123`.

**Measure** is the number that changed. Choose **Sum of a column** and tick the column, or choose **Count of records**.

**Group by** picks the categories to break the change into. They also decide what counts as **Moved**.

A column can be part of the key and also a category. With a key of country and year, you can still group by country. The measure cannot be used as either.

Give the comparison a **Name**. It starts as the later file's name.

## Number styles

The **Numbers** list appears when you sum a column.

| Choice | Meaning |
|---|---|
| **Detect automatically** | Metricroot looks at the values in each file |
| **1,234.56** | Comma groups thousands, point marks decimals |
| **1.234,56** | Point groups thousands, comma marks decimals |

Some values can be read two ways, such as `1,234`. If nothing else settles it, a check says which reading was used.

Metricroot accepts currency signs and codes, thousands separators, `(12.50)` and `12.50-` for negative numbers, and `%`. A `%` value is taken as written, so 12% counts as 12. Blanks and words such as `NULL`, `N/A` or `-` count as no value, which adds 0. Anything else that is not a number is reported.

## Filters

Filters limit the comparison to some records.

1. Under **Filters**, click **Add**.
2. Pick a column, a condition and a value.
3. Click **Add filter**. Remove a filter with its cross.

The conditions depend on the column:

- Text: is, is not, is one of, contains, is blank, is not blank
- Numbers: is, is not, is greater than, is at least, is less than, is at most, is one of, is blank, is not blank
- Dates: is, is not, is after, is on or after, is before, is on or before, is blank, is not blank

For **is one of**, separate values with commas, and leave out thousands separators. If the numbers have decimal commas, separate them with semicolons, such as 12,5; 13,5. Text must match exactly, including capitals, except with **contains**. Write dates as YYYY-MM-DD. With several filters, a record must meet all of them.

A record that is in both files but meets the filters in only one is shown as **Entered filter** or **Left filter**, not as new or removed.

## Before you run

The checks under **Before you run** look at your files with your current choices. Fix what you can, then click **Compare**. If the button is greyed out, the line under it says what is missing.

## Read the result

The top of the page shows the earlier total, the later total, the change and the change as a percentage. Below is one sentence that lists the records behind the change.

### The verdict

| Verdict | When | What to do |
|---|---|---|
| **Totals reconcile** | No serious check, and every record could be matched one to one | Use the result. Still read any notes |
| **Read with care** | A warning check, or records that could not be matched one to one | Open each warning with **Show rows** and judge its effect |
| **Do not rely on this** | A serious check, or an unexplained amount larger than the tolerance | Fix the files or the setup and run again |

New and removed records are normal results. They do not lower the verdict.

With **Do not rely on this**, the page shows **The breakdown is held back**. Click **Show the breakdown anyway** to see it, knowing it may mislead.

A reconciling total means the parts add up. It does not mean the data is correct.

Under the verdict, **Unexplained** is the part of the change that no record accounts for. **Show rows** on a check lists the rows behind it. **Show more checks** lists the rest.

### By kind of change

This reads as a sum: the earlier total, one line for each kind of change with its number of records and amount, then the later total. Click a line to see its records. Click it again to clear.

| Kind | Meaning | Amount |
|---|---|---|
| **New** | The key is only in the later file | The later value |
| **Removed** | The key is only in the earlier file | Minus the earlier value |
| **Changed** | In both files, the measure differs | Later minus earlier |
| **Moved** | In both files, a **Group by** column differs. The measure may differ too | Later minus earlier, counted once |
| **Entered filter** | In both files, only the later version meets the filters | The later value |
| **Left filter** | In both files, only the earlier version meets the filters | Minus the earlier value |
| **Uncertain** | The key is repeated or blank, or a value is not a number | Later rows minus earlier rows. An unreadable value counts as 0 |

Records that are the same in every selected way are not listed.

Rows with a repeated key are never paired. Each row is listed on its own, from both files.

### By category

This shows the change for each value of one **Group by** column. Switch columns with the buttons or list at the top right. Bars to the right add to the total and bars to the left take away. Colours show the kind of change.

A moved record appears as **Moved out** of its old value and **Moved in** to its new value. Click a name to see its records, or click one part of a bar. An empty value is shown as **(blank)**.

Up to 40 values are shown, largest change first. The rest are combined in one line, such as "12 others". Click it to see their records together. The CSV export lists every value.

## Evidence rows

The lower part of the window lists the records behind your selection. With nothing selected it is **All changed records**.

- The columns are the key, **Status**, **Effect**, the earlier and later measure, your categories, and the row numbers in each file.
- Click a column heading to sort. Click again to reverse.
- **Find a key or category** searches the list. The total of the rows in view is shown next to it.
- **Show all changes** clears the selection.
- Drag the top edge of this area to resize it.

Row numbers match a spreadsheet: the column names are usually row 1. For Parquet, the first record is row 1. In a CSV with line breaks inside quoted values, the number counts records, not lines.

### Record details

Click a row. A panel shows every paired column, earlier and later side by side, with differences highlighted. It also says why the record has its status. Use **Copy row** to copy it for pasting into a spreadsheet, and **Close record** to close the panel.

## Export

Click **Export**.

| Choice | What you get |
|---|---|
| **Report** | One HTML file to read or print |
| **All supporting rows** | A folder with `records.csv`, `summary.csv`, `categories.csv` and `manifest.json` |
| **Selected rows only** | The same folder, with `records.csv` limited to your selection |

**Save rows** above the table saves the current selection. It does not apply your search.

The report holds the verdict, checks, reconciliation, categories, settings, file fingerprints and the 200 records with the largest effect. The CSV files hold all of them. A cell that a spreadsheet could run as a formula gets an apostrophe in front.

Reports and CSV files contain your data. Share them with the same care as the files.

## Save and run again

Every comparison you run is saved and listed under **Comparisons**. Its menu has **Run on new files**, **Rename** and **Delete**. If it has several runs, choose an earlier one from the list at the top of the result.

For next week's files:

1. Open the comparison and click **Run on new files**.
2. Click **Use last later file as earlier**.
3. Add the new **Later file**.
4. Check the columns and click **Compare**.

Your columns, measure, categories and filters are kept.

## When each export holds only its own week

Some systems export only that week's rows. Week 11 and week 12 then share few keys or none. Nearly everything looks **Removed** and **New**. The check reads **No key appears in both files** or **Very few keys appear in both files**, and the verdict is usually **Do not rely on this**.

That is not a comparison of the same records. Do one of these:

- Export a period that covers both weeks, taken at two different times.
- Export everything, or everything still open, each week.
- If the key column is wrong, choose the right one under **Match on**.

If the two files are meant to hold different records, the new and removed lists only tell you what is in each file.

## Keyboard shortcuts

Tab moves through every control, including each bar in the charts. Return opens the records behind it.

On Windows, use Ctrl where this list says Command.

| Action | Keys |
|---|---|
| New comparison | Command+N |
| Compare, on the setup page | Command+Return |
| Run on new files | Command+R |
| Export report | Command+E |
| Export all rows | Command+Shift+E |
| Show or hide comparisons | Command+Option+S |
| Find in rows | Command+F |
| Show all changes | Command+0, or Escape |
| Move through rows | Up, Down |
| Move 10 rows | Page Up, Page Down |
| First or last row | Home, End |
| Copy the chosen row | Command+C |
| Close the record, then clear the selection | Escape |
| Clear a search box | Escape |
| Move between kinds of change | Up, Down, then Return |
| Move between category values | Up, Down, then Return |
| Step through the parts of a category bar | Left, Right |
| Change a set of buttons such as Theme | Left, Right |
| Open a saved comparison | Return |
| Delete a saved comparison (not the sample) | Delete (fn+Delete on most Mac keyboards), then confirm |

## Appearance and motion

Click **Appearance** at the bottom of the sidebar.

- **Theme**: **System**, **Light** or **Dark**.
- **Motion**: **System** follows your computer's reduce motion setting. **Reduced** turns animation off. **Full** keeps it on.

In a narrow window the sidebar is hidden. Use **View**, **Show Comparisons**.

## Where your data is kept

| System | Folder |
|---|---|
| macOS | `~/Library/Application Support/Metricroot` |
| Windows | `%APPDATA%\Metricroot` |

It holds your settings and, for each comparison, a read-only copy of both files, the run records and working databases. Your original files are never changed. The copies take disk space.

To delete one comparison, choose **Delete** from its menu. This removes its runs and stored copies and cannot be undone.

To delete everything, quit Metricroot and delete the folder above. On macOS you can also delete `~/Library/Caches/Metricroot`, which holds interface cache files. Exports you saved elsewhere stay where you put them.

## Troubleshooting

| What you see | What to do |
|---|---|
| **This is an old-style Excel file (.xls)** | Open it and save as .xlsx or CSV |
| **This workbook is password protected** | Remove the password, save a copy and use that |
| **This workbook cannot be opened** | The file is damaged or incomplete. Save it again from Excel |
| **This is Excel's temporary lock file** | Choose the file without the leading `~$` |
| Formulas had no saved value | Open the workbook in Excel, let it calculate, save it |
| Lines could not be read | Check the delimiter and quote marks, or export again |
| Accented letters look wrong | Save the file as UTF-8 |
| **The files may be the wrong way round** | Click **Swap files** on the setup page |
| **This looks like a change of unit** | Check whether one file is in cents or thousands |
| Many records show as **Moved** | Look for category values that differ in spelling or capitals |
| A change you know about is missing | Tick that column under **Group by**, or choose it as the **Measure** |
| Excel files take a long time | Save them as CSV |
| **Not enough disk space** | Free space, or delete old comparisons |
