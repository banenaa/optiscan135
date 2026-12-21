# The Mac application as a Homebrew cask

`optiscan-135.rb` is the cask of the application: `brew install --cask sasha-nordiclab/optiscan/optiscan-135`.
It lives in the tap `sasha-nordiclab/homebrew-optiscan` as `Casks/optiscan-135.rb`. For a release,
`packaging/macos/release.sh` builds the application, puts it into a disk image and writes the cask with the new version and
checksum into `local/appbuild/dist/`; it prints the two commands that publish (the GitHub release, the cask
into the tap). The application is signed ad hoc, so the cask takes the quarantine mark off after the install.
