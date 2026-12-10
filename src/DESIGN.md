# MarketVedaPro design: "Rupee note colours"

World: the Mahatma Gandhi series rupee notes. Each section is a denomination with its own colour; the page opens on a "note band" with guilloche lines in that colour.

## Colour
- Ground #0c0d10, surfaces #15171c / #1c1f26, ink #f2efe6 (cream), muted #a3a19a. Light theme: paper #f6f3ec, ink #1d1b16.
- Section colours (dark / light): Today lavender #a99bff/#6a58e0 · Tomorrow blue #4cb9e6/#1678a8 · F&O magenta #e85aa3/#b42a72 · Markets lime #b7d14f/#5f7a12 · Stocks copper #d99a66/#9a5a2a · IPOs orange #f3a03f/#b4610a · Allotment stone #bdb8a6/#6b6656 · Gold #e7c350/#93700c · Watchlist rose #e58a8a/#b3454a.
- Gains #3fd08f, losses #ff6f7d. Green/red are used only for price direction.

## Type
- Martel ExtraBold (Indian serif) for headings and headline figures; Hind (Indian Type Foundry) 400–700 for everything else. Self-hosted in /fonts (OFL).
- Sizes: band title 26–34px, headline figure 34–46px, card title 19px, body 15px, small 12.5px. Prices use tabular numerals.

## Signature
- Note band at the top of every page: section-colour gradient, guilloche lines, a round "seal" with the denomination (₹100 Today, ₹50 Tomorrow, ₹2000 F&O, ₹20 Markets, ₹10 Stocks, ₹200 IPOs, ₹500 Allotment, Au Gold, ★ Watchlist) and, where the figure moves, today's line.
- A 2px line in the section colour under the top bar; the active tab takes its section colour.

## Components
- Cards: 18px radius, 1px hairline border, no shadows. Rows: 40px round logo, name/sub, price + change.
- Tabs: segmented control; active = section colour tint.
- Bottom bar: full width, 9 tabs, icon in a tinted pill when active.
