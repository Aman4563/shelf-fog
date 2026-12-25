# Data terms

`shelffog fetch` downloads each source to a local folder, from one fixed commit, and refuses a file
whose size or SHA-256 differs from [`data.lock`](../data.lock). Of the sales, this repository holds
only the [small data files](#the-small-data-files-for-the-browser) described below.

## Weekly shop sales

The sales are real. They come from the **VN2 Inventory Planning Challenge**, organised by Nicolas
Vandeput (SupChains) and sponsored by Flieber, Daybreak and SupChains, under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The publisher asks for this citation:

> Vandeput, N. (2025). VN2 Inventory Planning Challenge. Organized by Nicolas Vandeput
> (SupChains). Sponsored by Flieber, Daybreak and SupChains.
> <https://supchains.com/vn2-inventory-competition/>

The files are read from [SupChains/VN2](https://github.com/SupChains/VN2) at commit
[`41058c5`](https://github.com/SupChains/VN2/tree/41058c56e6e981f97f2a584a563f51ae8434d6a3). They are
also archived under the DOI [10.5281/zenodo.23265105](https://doi.org/10.5281/zenodo.23265105). None
of the publisher's code is run or copied here. The publisher does not endorse this project.

The tests hold [six small order files](../tests/fixtures/official/README.md) of the publisher's
benchmark, unchanged, and a version of that benchmark written for this project. They check that the
simulated shop charges what the publisher's does.

### The small data files for the browser

[`web/bundle/`](../web/bundle/) holds the sales of 12 of the 599 pairs of a product and a store, up
to the week of 10 April 2023, under the same licence. We changed them in this way: we chose rows,
left out later weeks, and wrote the sales of weeks marked as out of stock as 0, with a mark. A third
file holds what one of all 599 pairs sold in each week, on average. From 17 October 2022 on, these are
the sales of [simulated shops](method.md#the-shop-in-the-browser). It also holds what such shops left
over and missed in half a year, summed over 573 pairs. The files themselves name the source and the rule
that chose the rows.
[`scripts/make_bundle.py`](../scripts/make_bundle.py) makes them again, and a test compares. The rule
reads only the sales before the game and which weeks have no usable record, never a planner's result.
The study had already run its planners on all 599 rows over these weeks.

### What the files hold

Weekly units sold of 297 products in 67 stores of an anonymous retail chain: 599 pairs of a product
and a store, from 12 April 2021 to 3 June 2024. Each week is named by its Monday. The product, store
and group codes are anonymous.

A second file says for each week whether any stock was left at its end. By default this project stops
both files at 8 April 2024, the last week the competitors knew before they ordered.

### What the files can't show

- **Demand.** They hold what was sold. When a shelf was empty, people may have wanted more.
- **Shelves that emptied part-way through a week.** After a product's first sale in a store, every
  week marked as out of stock has zero sales. A week with some sales is never marked, even if the
  shelf was empty by Friday.
- **When a store began to stock a product.** Before the first sale, most weeks are marked as out of
  stock. That mostly looks like "not sold here yet", not an empty shelf.
- **Mistakes in the marks.** The publisher warns that some may be wrong.

## Daily fresh-food sales

These sales are real too. They come from **FreshRetailNet-LT** by Dingdong-Inc, under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The publisher's citation has no author
names or paper number yet, so this is the credit we give:

> Dingdong-Inc (2026). FreshRetailNet-LT: A Stockout-Annotated Censored Demand Dataset for Latent
> Demand Recovery and Forecasting in Fresh Retail. Version 1.0.
> <https://huggingface.co/datasets/Dingdong-Inc/FreshRetailNet-LT>

`shelffog fetch fresh-lt` reads the training file (315 MB) at revision
[`dcf7246`](https://huggingface.co/datasets/Dingdong-Inc/FreshRetailNet-LT/tree/dcf724623c45d4b0029521297618eff1a95668ec).
The files are not republished here: this repository holds only totals and shares computed from them.
We changed the data in three ways: we left out days, chose rows, and estimated demand on days with an
empty shelf. The publisher does not endorse this project.

To see which rows were already public, we compare with an earlier set by the same publisher, under the
same licence. `shelffog fetch fresh-50k` reads its training file (106 MB) at revision
[`c374e85`](https://huggingface.co/datasets/Dingdong-Inc/FreshRetailNet-50K/tree/c374e85975c82816c495acfa904cc55ab14a47d3):

> Wang, Y., Gu, J., Long, L., Li, X., Shen, L., Fu, Z., Zhou, X., & Jiang, X. (2025).
> FreshRetailNet-50K: A Stockout-Annotated Censored Demand Dataset for Latent Demand Recovery and
> Forecasting in Fresh Retail. [arXiv:2505.16319](https://arxiv.org/abs/2505.16319)

### Days held back

Days after 15 January 2025 are kept for a final test. The code refuses to load them, they are in no
figure here, and the publisher's separate evaluation file, which lies wholly after that day, is never
downloaded.

### What the fresh-food files can't show

- **Demand on days with an empty shelf.** Any figure for it is our estimate. The
  [data profile](data-profile.md) says how it is made and how often it is used.
- **Units or money.** The publisher multiplied all sales by an undisclosed number.
- **Deliveries, stock levels, prices, shelf life or waste.**

## Browser model

`shelffog fetch browser-model` downloads a small forecasting model for a check that runs in a browser:
[Chronos-Bolt Tiny](https://huggingface.co/amazon/chronos-bolt-tiny) by Amazon, in the
[browser version](https://huggingface.co/TSFM-ai/chronos-bolt-tiny-onnx-browser) exported by TSFM.
Both are under Apache-2.0. The model is not in this repository.
