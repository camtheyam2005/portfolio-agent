# A little about the work.

I'm **Catelyn Yam**. This portfolio brings together my ongoing projects in
electronics, interfaces, and automation.

Each entry is a place for the idea, the documented approach, and the questions
still open. The collection will grow alongside the work.

The graphic covers are original poster studies used as placeholders. They set
the visual direction while project photographs, diagrams, and screenshots are
prepared. They do not depict completed hardware or verified project outcomes.

## Source index

| Source notes | How they are used |
| :--- | :--- |
| [FPGA gaming platform](sources/fpga.md) | Original WSL project notes; in development. |
| [PortfolioAgent](sources/portfolio-agent.md) | Original WSL project notes, including creator and intended model. |
| [Electrochemistry PCB & automation](sources/electrochem.md) | Illustrative scaffold based on a supplied topic. |
| [Impedance interface](sources/impedance.md) | Illustrative scaffold based on a supplied topic. |
| [LED PCB](sources/led.md) | Illustrative scaffold based on a supplied topic. |

Source pages are public snapshots deliberately included for this sample site.
Local `knowledge/` notes are sent to the configured NVIDIA endpoint during live
generation. Put only material you intend to share with that provider in those files.
Keep credentials and private documents outside `knowledge/` and `docs/`.

## Reading the status labels

**In development** describes a documented project-level status. It does not
prove that individual contributions are complete. **Illustrative · verify**
identifies a sample entry whose topic has been supplied but whose engineering
details have not been verified.

## About this implementation

The project combines the existing WSL NVIDIA agent and loop monitor with a
review workflow, a reproducible uv environment, offline tests, and a MkDocs
Material website. Current CLI behavior is described in [Inside the agent](system.md).
The original PortfolioAgent case study preserves what its source notes establish;
update the notes when you want to document new implementation milestones.
