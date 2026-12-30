### Changed
- Starting the controller's own cluster entry moved out of the main start-up file into the cluster code. Nothing changes in how taOS behaves; the main file is back under its size limit, so the checks of every pull request can pass again.
