# Add a fetch command for the supplier price list

The nightly job needs to download the supplier's price list from a URL given
on the command line. Add a `fetch` command next to `sync`, with an option for
how often a failed download is tried again.
