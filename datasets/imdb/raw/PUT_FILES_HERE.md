# IMDb files go in this folder

The notebook (step 4) downloads them here by itself.  If you download them by hand from
https://datasets.imdbws.com/ , save all seven **with exactly these names** (do not unpack):

* `title.basics.tsv.gz`
* `name.basics.tsv.gz`
* `title.akas.tsv.gz`
* `title.principals.tsv.gz`
* `title.crew.tsv.gz`
* `title.episode.tsv.gz`
* `title.ratings.tsv.gz`

About 2 GB in total.  When all seven are present the notebook uses them as they are and
records their SHA-256 in `download_manifest.json`.  IMDb updates the files daily, so row
counts will differ slightly from the shipped results.

**Licence: personal and non-commercial use only.**  Never share or redistribute these files.
