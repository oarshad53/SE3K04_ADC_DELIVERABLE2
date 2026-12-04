@echo off
cd /d "%~dp0"
start "Hospital Monitoring" py -3 open_ms.py
start "ADC-01" py -3 open_adc.py --cabinet ADC-01
