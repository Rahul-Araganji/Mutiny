# Third-party material

None of this is stored in this repository. `setup_wsl.sh` downloads it at a fixed version.

- **AWS CardDemo** (Apache License 2.0): the COBOL program CBTRN02C, its copybooks and sample data.
  https://github.com/aws-samples/aws-mainframe-modernization-carddemo
- **V2-Digital aisdlc-carddemo** (Apache License 2.0), commit 0cdf1ab: the GnuCOBOL harness and the
  published reference outputs that Mutiny runs against. https://github.com/V2-Digital/aisdlc-carddemo

The planted faults in `mutiny/mutants.py` quote single lines of CBTRN02C in order to change them.
Screenshots and `data/` contain short excerpts and outputs of that program.
