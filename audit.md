# 🛡️ Bhavana Voice Controller — System Audit & Verification

This project includes a comprehensive, verified audit report and verification guide.

- For the full detailed audit report and testing checklist, please see: **[`utilities/audit.md`](file:///c:/Users/hkphi/OneDrive/Desktop/bhavana_rtos/utilities/audit.md)**.
- For setup, initialization, and diagnostic scripts, please see: **[`utilities/README.md`](file:///c:/Users/hkphi/OneDrive/Desktop/bhavana_rtos/utilities/README.md)**.

### Quick Audit Run
```bash
# 1. Check system diagnostics (mic, Ollama, serial port, Python environment)
python utilities/device_doctor.py

# 2. Run the 109-test verification suite
python -m pytest host/tests/ -v --tb=short
```
