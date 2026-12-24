# Mock knowledge file: Mira Vantongeren

<!-- This file is synthetic. Mira, her employers and her projects do not exist.
     It shows every piece of syntax that docs/design/01-knowledge-and-ingest.md defines. -->

## About me `[public #about]`

I am Mira Vantongeren, a software engineer who builds control software for greenhouses.
I live near Ghent and I have worked with C++ and Python for eight years.

### Languages `[#languages]`

<!-- No visibility mark: this section inherits "public" from "About me". -->

- Dutch: native
- English: fluent
- Esperanto: beginner

### Home address `[private]`

12 Example Lane, Ghent. This text must never appear in the public index.

## Work `[public]`

### Tallgrass Systems `[#work-tallgrass]`

I have worked at Tallgrass Systems since March 2022. I maintain **GrowBus**, the message layer between sensors and controllers, written in C++20. Version 3.2 cut message loss from 2% to 0.1%.

<!-- Editor note: check the 0.1% figure with the release notes before beta. -->

### Orrery Labs `[#work-orrery]`

From 2018 to 2022 I wrote Python tools for telescope calibration at Orrery Labs. I also ran the CI/CD pipeline and trained two interns.

[TO FILL: describe the calibration method]

### Tools I use `[#work-tools]`

| Tool | Used for | Since |
| --- | --- | --- |
| C++20 | GrowBus | 2020 |
| Python 3.14 | Test tools and data analysis | 2018 |
| Node.js | The GrowBus dashboard | 2023 |
| CAN bus | Talking to valve controllers | 2022 |

## Questions and answers `[public]`

### Q: What is your biggest achievement? `[#qa-achievement]`

I rewrote the GrowBus retry logic. Message loss fell from 2% to 0.1%, and growers stopped calling us at night.

### Q: Do you give talks? `[#qa-talks]`

[TO FILL: list the two meetup talks]

### Q: How much did GrowBus cost to build? `[fixed #qa-budget]`

I don't share project budgets here. Please email me if you have a question about GrowBus.

### Q: Are you an AI or the real person? `[fixed #qa-ai]`

You are talking to an AI assistant that answers on Mira's behalf. It can make mistakes. You can reach the real Mira by email.

### Q: What salary do you expect? `[private]`

[TO FILL]

## Ideas for later

This top-level section has no mark, so it is private. Ingest lists it in its report.

### Sensor kit for schools `[public #idea-sensor-kit]`

I am designing a small kit that lets pupils measure light and soil moisture.
