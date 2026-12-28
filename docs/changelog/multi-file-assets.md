### Added

- The native API lists every file of an item (`parts`) and says whether some of them are missing (`incomplete`), and a file removal answers for each file. Transfer protection, unused downloads, file removal, file analysis and sizes cover all of them.
- A download whose item is several files is imported as one: all of them are published together, an upgrade removes the whole old set, and an import that was interrupted is finished after a restart. Until it is finished the title cannot be organized, removed with its files or imported over.
- An item whose file has several parts stays recorded and monitored when some of them go missing from disk, and reads as whole again once they are back. It is forgotten only when every primary part is gone.

### Fixed

- A title's size and its season sections' sizes on its own page count a file that two episodes share once, as the Library does.
- Adding or changing a title with the offline CLI (`--database`) saves nothing when its path is refused; before, the title was saved without it.
