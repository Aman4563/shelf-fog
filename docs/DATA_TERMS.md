# Data terms

This repository does not hold the sales data. `shelffog fetch vn2` downloads it to a local folder,
from one fixed commit, and refuses a file whose size or SHA-256 differs from
[`data.lock`](../data.lock).

## Shop sales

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

## Browser model

`shelffog fetch browser-model` downloads a small forecasting model for a check that runs in a browser:
[Chronos-Bolt Tiny](https://huggingface.co/amazon/chronos-bolt-tiny) by Amazon, in the
[browser version](https://huggingface.co/TSFM-ai/chronos-bolt-tiny-onnx-browser) exported by TSFM.
Both are under Apache-2.0. The model is not in this repository.
