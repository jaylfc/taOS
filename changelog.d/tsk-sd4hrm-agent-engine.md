### Fixed
- The taOS Agent answers on a fresh install. taOS now fetches the program the agent runs on by itself, in the background and once; before, the chat asked you to install it by hand, and the version you got that way did not work.
- If you write to the agent while it is still getting ready, you see how far it is and your message goes out by itself as soon as it can.
- When the setup fails, the chat says why in plain words (no internet, no room, damaged download) and has a Repair button. taOS also tries again by itself.
- Each message to the taOS Agent reaches it once; it used to arrive twice.
- A download that stops halfway is given up after a minute without data and tried again later; before, the agent could stay on "getting ready" for ever. When a later try works, the failure message goes away by itself.
- On a Mac, or when a data folder moves to a computer with another processor, taOS no longer tries to run the wrong program and says that it cannot set up the agent there.
- If you pointed taOS at your own copy of the agent's program, a failed download no longer shows as a broken agent.
- When the agent does not start after the setup, the chat says that your message was not delivered.
