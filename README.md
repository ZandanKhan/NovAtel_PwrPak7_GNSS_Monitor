NovAtel PwrPak7 GNSS Satellite Monitor R01

I developed a Python-based GNSS satellite monitoring application for the NovAtel PwrPak7 and OEM7 receiver platform.

The purpose of this application is to convert the receiver’s large and difficult-to-read TRACKSTATA output into a clear, live monitoring dashboard.

The standard NovAtel TRACKSTAT output contains information for many receiver hardware channels in one long comma-separated message. Although this information is useful, it is difficult to review directly in a Windows Command Prompt.

The NovAtel PwrPak7 Satellite Monitor R01 reads the receiver data through a USB serial connection, decodes the tracking-status information, and presents the results in a structured graphical interface.

Main Features

The application provides:

Automatic detection of available Windows COM ports
Default configuration for COM14 and 115200 baud
Connect and Disconnect controls
Live receiver communication indicator
Total number of satellites observed
Total number of satellites with code lock
Satellite count by constellation
GPS, GLONASS, Galileo, BeiDou, QZSS, SBAS and NavIC support
Individual signal monitoring, including L1, L2 and L5
C/N₀ signal-strength display in dB-Hz
Code-lock and phase-lock indication
Continuous lock-time monitoring
Doppler measurement
Tracking-state display
Observation rejection status
Pseudorange measurement
Filtering by constellation
Option to show or hide idle receiver channels
Option to display primary signals only
CSV export for reporting and further analysis
Colour-Coded Status

The application uses colour-coded rows to make receiver performance easier to understand.

Status	Meaning
GOOD	Signal has code lock, phase lock and a suitable C/N₀ level
MARGINAL	Signal has code lock, but the C/N₀ level is relatively low
SEARCHING	Receiver channel is assigned, but the signal is not fully locked
IDLE	Receiver hardware channel is not actively tracking a signal

This allows a technician or engineer to quickly identify which satellites and frequencies are being received correctly.

Typical Applications

The monitor can be used for:

GNSS antenna verification
GPS L1, L2 and L5 signal checks
GNSS repeater-system troubleshooting
RF distribution network testing
Cable-loss and splitter-loss investigations
Receiver lock-time monitoring
Indoor GNSS coverage verification
Production testing
Engineering validation
Satellite visibility checks
GNSS simulator testing
Pre-test and post-test receiver verification

The application is particularly useful when determining whether a problem is related to the receiver, antenna, RF cable, amplifier, splitter, repeater or satellite-signal availability.

The receiver command used by the application is:

LOG TRACKSTATA ONTIME 1

This requests updated satellite tracking information once every second.

When the application disconnects, it sends:

UNLOG TRACKSTATA

This stops the continuous TRACKSTAT output.

Requirements
1. Supported Computer

Recommended operating system:

Windows 10
Windows 11

The application is designed primarily for a Windows computer because NovAtel USB serial connections normally appear as Windows COM ports.

2. Python Version

Recommended Python versions:

Python 3.10
Python 3.11
Python 3.12
Python 3.13

Python 3.10 or newer is recommended.

During Python installation, enable:

Add Python to PATH

To verify the installed Python version, open Command Prompt and run:

py --version

Expected result:

Python 3.13.1

The exact version may be different.

3. Required Python Package

The application requires one external Python package:

pyserial

Install it using:

py -m pip install pyserial

Verify the installation:

py -m pip show pyserial

A successful installation will display information similar to:

Name: pyserial
Version: 3.5
4. Tkinter GUI Support

The graphical interface uses tkinter.

Tkinter is normally included with the standard Windows Python installation from Python.org.

Verify Tkinter using:

py -m tkinter

A small Tkinter test window should open.

No separate Tkinter installation is normally required on Windows.

5. Hardware Requirements

The following hardware is required:

NovAtel PwrPak7 or compatible OEM7 receiver
GNSS antenna
Appropriate antenna cable
USB cable or serial connection
Windows computer
Available receiver COM port
Suitable GNSS signal source

The signal source may be:

Outdoor GNSS antenna
Indoor GNSS repeater
Conducted GNSS RF distribution system
GNSS simulator
6. Receiver Communication Requirements

The receiver must appear in Windows Device Manager as a COM port.

Example:

NovAtel USB Serial Port (COM14)

To check the assigned COM port:

Open Windows Device Manager.
Expand Ports (COM & LPT).
Locate the NovAtel receiver.
Record the assigned COM-port number.

The application defaults to:

COM14
115200 baud
8 data bits
No parity
1 stop bit

The baud rate selected in the application must match the active baud rate of the receiver port.

7. Python Script

The required script file is:

NovAtel_PwrPak7_Satellite_Monitor_R01.py

Keep the script in a folder with a simple path, for example:

C:\NovAtel_Monitor

The folder would contain:

C:\NovAtel_Monitor\NovAtel_PwrPak7_Satellite_Monitor_R01.py
Installation Procedure
Step 1: Install Python

Install Python for Windows and confirm:

py --version
Step 2: Install PySerial

Run:

py -m pip install pyserial
Step 3: Connect the PwrPak7

Connect the receiver to the computer through USB.

Confirm the COM port in Device Manager.

Step 4: Copy the Script

Copy the Python script into:

C:\NovAtel_Monitor
Step 5: Open Command Prompt

Press:

Windows Key + R

Enter:

cmd

Press Enter.

Step 6: Change to the Application Folder

Run:

cd C:\NovAtel_Monitor
Step 7: Start the Application

Run:

py NovAtel_PwrPak7_Satellite_Monitor_R01.py

The graphical interface should open.

How to Use the Application
Connect the PwrPak7 receiver to the computer.
Confirm the receiver COM port.
Start the Python application.
Select the appropriate COM port.
Select the receiver baud rate.
Press Connect.
Wait for the communication indicator to turn green.
Review the satellite table.
Use the constellation filter to display a specific GNSS system.
Enable Primary signals only when a simplified display is required.
Enable Show idle hardware channels when detailed receiver-channel analysis is required.
Use Export Current View to CSV to save the displayed results.
Press Disconnect before closing the application.
Understanding the Main Fields
Field	Description
Status	Application assessment of the signal condition
Constellation	GPS, GLONASS, Galileo, BeiDou or another GNSS system
PRN / Slot	Satellite identification number
Signal	L1, L2, L5 or another tracked signal
C/N₀	Received carrier-to-noise density in dB-Hz
Lock Time	Time the receiver has continuously tracked the signal
Doppler	Measured frequency shift caused by relative satellite motion
Code Lock	Indicates valid ranging-code synchronization
Phase Lock	Indicates carrier-phase tracking
Tracking State	Current internal receiver-channel state
Observation Status	Indicates whether the measurement is valid or rejected
Pseudorange	Apparent distance between the receiver and satellite

A pseudorange value such as:

20,292,569.967 m

indicates that the receiver has calculated a valid satellite range measurement.

A pseudorange value of:

0.000 m

normally indicates that the signal does not currently have code lock or that the ranging measurement is not available.

Minimal requirements.txt

A requirements.txt file for this application only requires:

pyserial>=3.5

Install the requirements using:

py -m pip install -r requirements.txt

Tkinter is part of the standard Python installation and does not need to be included in requirements.txt.

Common Problems
COM Port Cannot Be Opened

Typical message:

Access is denied

Possible causes:

NovAtel Application Suite or NovAtel Connect is using the same port
Another terminal application has COM14 open
The wrong COM port was selected
The USB connection was interrupted

Only one program can normally control a serial COM port at a time.

Close other receiver applications before connecting.

No Satellite Data Appears

Check:

Antenna connection
Antenna power
RF cable
Receiver baud rate
Correct COM port
Outdoor sky visibility
GNSS repeater operation
RF distribution-system frequency coverage
L2 or L5 Remains in Searching Mode

Possible causes include:

Antenna does not support the frequency
RF amplifier is L1-only
GNSS repeater is L1-only
Splitter or filter does not cover L2 or L5
Excessive RF cable loss
Receiver channel configuration
Signal is too weak
Satellite is not transmitting the selected signal
Application Does Not Start

Run:

py NovAtel_PwrPak7_Satellite_Monitor_R01.py

If PySerial is missing, install it using:

py -m pip install pyserial

If the py command is unavailable, try:

python NovAtel_PwrPak7_Satellite_Monitor_R01.py
Incorrect Baud Rate

Try the common NovAtel baud rates:

9600
19200
38400
57600
115200
230400
460800

The application and receiver must use the same baud rate.

Recommended Distribution Folder

For sharing the application with other users, organize the files as follows:

NovAtel_PwrPak7_Monitor_R01
│
├── NovAtel_PwrPak7_Satellite_Monitor_R01.py
├── requirements.txt
├── README.txt
└── Start_NovAtel_Monitor.bat

Suggested batch-file contents:

@echo off
title NovAtel PwrPak7 Satellite Monitor R01
cd /d "%~dp0"

py NovAtel_PwrPak7_Satellite_Monitor_R01.py

if errorlevel 1 (
    echo.
    echo The application could not start.
    echo.
    echo Install the required package using:
    echo py -m pip install pyserial
    echo.
    pause
)

The user can then launch the application by double-clicking:

Start_NovAtel_Monitor.bat

This removes the need to manually open Command Prompt and enter the Python command.
