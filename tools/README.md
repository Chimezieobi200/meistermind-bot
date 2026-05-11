# Tools

Python scripts for deterministic execution. Each script does one thing reliably.

## Conventions
- Scripts read config/inputs from arguments or `.env`
- Scripts write outputs to `.tmp/` or directly to cloud services
- Scripts exit with code 0 on success, non-zero on failure
- Add a brief docstring at the top of each script describing its purpose and usage
