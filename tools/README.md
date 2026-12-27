# Rebuilding the bundled libraries

Not needed to use or edit POCKET OS. `web/vendor/` is already built. To update it on a computer with Node.js:

```sh
npm i @xterm/xterm@5.5.0 @xterm/addon-fit@0.10.0 esbuild marked dompurify codemirror @codemirror/{state,view,commands,language,search,autocomplete,lang-html,lang-css,lang-javascript,lang-python,lang-json,lang-markdown,lang-xml,legacy-modes} @lezer/highlight
for f in cm xt md; do npx esbuild $f.js --bundle --minify --format=esm --target=safari15 --legal-comments=eof --outfile=../web/vendor/$f.js; done
```

Bundled: CodeMirror 6 (MIT), xterm.js 5.5 (MIT), marked 18.4 (MIT), DOMPurify 3.5 (MPL-2.0 or Apache-2.0).
