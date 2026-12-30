# Related work — working draft (custom direction)

Scope requested by the course: visual imitation, dual-arm manipulation and staged control,
recording for each work its inputs, supervision, metrics, limitations and relation to this
project. This draft supports the classroom presentation's *Related Work* slide (30 Dec 2026);
per the course plan, **B (Hongde Hao) is the primary author of record** for the literature
review deliverable and all members read one group of papers.

## Summary table

| Direction | Representative work | Input & supervision | Metric | Limitation | Relation to this project |
|---|---|---|---|---|---|
| End-to-end visuomotor imitation | **ACT / ALOHA** — Zhao, Kumar, Levine, Finn, RSS 2023 (arXiv:2304.13705) | 4 RGB cameras + joint positions; ~50 human tele-operation demonstrations per task; predicts action chunks with a CVAE transformer | Task success rate over trials | Task-specific demonstrations; no language grounding; transformer inference is heavy for a CPU-only bench | Same low-cost tele-operation recipe behind our LeRobot v3.0 SO-101 demonstrations (30 Hz, 40/80 episodes); action chunking is our natural next step beyond single-step ridge |
| End-to-end visuomotor imitation | **Diffusion Policy** — Chi et al., RSS 2023 / IJRR 2024 (arXiv:2303.04137) | RGB (+ proprioception); demonstrates action sequences; conditional denoising over action horizons | Task success rate (Robomimic, Push-T, real tasks) | Iterative sampling latency; needs a reasonable number of demonstrations | Handles multimodal demonstrations where a one-step regressor averages modes; candidate replacement for ridge in our RGB closed-loop evaluation |
| Generalist / vision-language-action | **Octo** — Octo Model Team, RSS 2024 (arXiv:2405.12213); **OpenVLA** — Kim et al., CoRL 2024 (arXiv:2406.09246) | RGB + language instructions; large-scale robot-data pretraining (Open X-Embodiment); fine-tuned per task/embodiment | Success rate after fine-tuning | Needs large data and compute; sim-to-real and embodiment gaps; opaque failure modes | Our barrier + instruction sort is a small, fully local analogue of instruction-conditioned control; we use a binary colour-to-zone instruction instead of free-form language |
| Analytic visual servoing & pick-place | **Visual servo control I/II** — Chaumette & Hutchinson, IEEE Robotics & Automation Magazine 13(4), 2006; 14(1), 2007; **Transporter Networks** — Zeng et al., CoRL 2020 (arXiv:2010.15920) | Image features or RGB-D views → 3-D control; no learning (servoing) or demonstrations (Transporter) | Convergence / image or pose error; task success rate | Sensitive to calibration, occlusion, depth and local minima; top-down assumptions | Direct basis of our calibrated front camera and hand-written geometric RGB controller (cube segmentation → table-plane mapping → bounded joint targets), which reaches 58/60 |
| Instruction-conditioned long-horizon manipulation | **CLIPort** — Shridhar, Manuelli, Fox, CoRL 2021 (arXiv:2109.12098); **CALVIN** — Mees et al., IEEE RA-L 2022 (arXiv:2112.03227) | RGB-D + language; demonstrations (CLIPort) or 34 h tele-operation (CALVIN); success over long instruction sequences | Task success rate; long-horizon sequence completion | Short-horizon tabletop (CLIPort); simulated benchmark (CALVIN); language diversity limited | Our custom task adopts this evaluation idea: two colour-to-zone mappings, a fixed barrier, and success over a multi-stage, dual-arm episode; task is specified but not yet evaluated |
| Learning-from-demonstration context | **Recent Advances in Robot Learning from Demonstration** — Ravichandar, Polydoros, Chernova, Billard, Annual Review of Control, Robotics, and Autonomous Systems 3:297–330, 2020 | Survey of demonstration-based methods and supervision signals | — | — | Positions our ridge baseline as direct single-step regression, in contrast to structured or chunked policies |

## Gap this project addresses

1. Most strong results rely on many task-specific demonstrations or large-scale pretraining.
   Few comparisons place a **privileged upper bound**, an **analytic RGB controller** and a
   **learned RGB policy** on identical starts, physics and success criteria.
2. Offline regression error is often reported without its closed-loop consequence. Our
   matched-seed evaluation shows ridge beating the hold baseline on offline MAE on all three
   tasks while succeeding in 0 of 60 closed-loop episodes.
3. The custom direction asks for instruction following, dual-arm coordination, a fixed barrier
   and route replanning — the combination is close to CLIPort/CALVIN in spirit but small enough
   to run locally on the shared bench.

## Design notes for the custom barrier + instruction sort

- **Instructions:** at least two mappings, e.g. "red → right, green → left" and the swapped
  mapping; train/dev split by episode and an unseen-instruction test set.
- **Obstacle:** fixed barrier between the cube start region and the goal zones; vary barrier
  position across layouts; check contact and collision events.
- **Comparison:** fixed-order policy vs instruction-conditioned replanning; metrics: success
  rate, steps used, collision rate, representative failures.
- **Keep the base Sort intact:** the custom scene is a separate experiment configuration and
  must not change the benchmark Sort success rate.
- **Primary metric:** closed-loop success on frozen evaluation seeds; offline MAE secondary.

## References

1. T. Z. Zhao, V. Kumar, S. Levine, C. Finn. *Learning Fine-Grained Bimanual Manipulation with Low-Cost Hardware.* RSS 2023. arXiv:2304.13705.
2. C. Chi, S. Feng, Y. Du, Z. Xu, E. Cousins, R. Tedrake, S. Wu. *Diffusion Policy: Visuomotor Policy Learning via Action Diffusion.* RSS 2023 (IJRR 2024). arXiv:2303.04137.
3. Octo Model Team, D. Ghosh, H. Walke, K. Pertsch, et al. *Octo: An Open-Source Generalist Robot Policy.* RSS 2024. arXiv:2405.12213.
4. M. J. Kim, K. Pertsch, S. Karamcheti, et al. *OpenVLA: An Open-Source Vision-Language-Action Model.* CoRL 2024. arXiv:2406.09246.
5. F. Chaumette, S. Hutchinson. *Visual servo control, Part I: Basic approaches.* IEEE Robotics & Automation Magazine 13(4):82–90, 2006; *Part II: Advanced approaches.* 14(1):109–118, 2007.
6. A. Zeng, P. Florence, J. Tompson, S. Welker, J. Chien, M. Attarian, T. Armstrong, I. Krasin, D. Duong, V. Sindhwani, J. Lee. *Transporter Networks: Rearranging the Visual World for Robotic Manipulation.* CoRL 2020. arXiv:2010.15920.
7. M. Shridhar, L. Manuelli, D. Fox. *CLIPort: What and Where Pathways for Robotic Manipulation.* CoRL 2021. arXiv:2109.12098.
8. O. Mees, L. Hermann, E. Rosete-Beas, W. Burgard. *CALVIN: A Benchmark for Language-Conditioned Policy Learning for Long-Horizon Robot Manipulation Tasks.* IEEE RA-L 2022. arXiv:2112.03227.
9. H. Ravichandar, A. S. Polydoros, S. Chernova, A. Billard. *Recent Advances in Robot Learning from Demonstration.* Annual Review of Control, Robotics, and Autonomous Systems 3:297–330, 2020.

*Working draft prepared 30 Dec 2026 to support the class presentation; B owns the final literature-review submission.*
