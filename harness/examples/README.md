# Examples

`hello-target/` is a nested throwaway git repo used as a target for e2e-testing
the autonomous coding harness. It is gitignored by the outer repo (not tracked
here) and is recreated locally when needed. To recreate it:

```
mkdir -p harness/examples/hello-target/{src,tests}
cd harness/examples/hello-target
git init
# add README.md, src/greet.py, tests/test_greet.py, pytest.ini, .gitignore
git add -A && git commit -m "Initial commit: hello-target toy project"
```
