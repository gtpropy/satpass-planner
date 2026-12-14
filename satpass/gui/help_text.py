HELP_HTML = """
<h2>Step by step</h2>
<ol>
<li><b>Satellites.</b> Paste a TLE link and press <b>Load</b>. Examples:
<ul>
<li><code>https://celestrak.org/NORAD/elements/gp.php?INTDES=2025-292&amp;FORMAT=tle</code> (one launch)</li>
<li><code>https://celestrak.org/NORAD/elements/gp.php?GROUP=amateur&amp;FORMAT=tle</code> (amateur radio)</li>
<li><code>67001</code> (one satellite by NORAD number)</li>
</ul>
No internet? Use <b>Open a TLE file</b> or <b>Paste TLE text</b>. Tick the satellites you want.</li>
<li><b>Ground station.</b> Latitude is positive north, longitude positive east. Pick your time zone.</li>
<li><b>Period and filters.</b> Choose dates, then press <b>Calculate passes</b>.</li>
<li><b>Results.</b> Check the table, then save as Excel, PDF or CSV.</li>
</ol>

<h2>Words used</h2>
<table cellpadding="4">
<tr><td><b>TLE</b></td><td>Two-Line Element set: the numbers that describe a satellite's orbit.</td></tr>
<tr><td><b>AOS</b></td><td>Acquisition Of Signal. The satellite rises above your horizon.</td></tr>
<tr><td><b>LOS</b></td><td>Loss Of Signal. The satellite sets.</td></tr>
<tr><td><b>Elevation</b></td><td>Angle above the horizon. 0 = horizon, 90 = straight up.</td></tr>
<tr><td><b>Azimuth</b></td><td>Compass direction from true north. 90 = east, 180 = south.</td></tr>
<tr><td><b>Doppler</b></td><td>How far the radio frequency shifts. At AOS you hear it higher, at LOS lower.</td></tr>
<tr><td><b>Sunlit</b></td><td>The satellite is in sunlight (not in Earth's shadow).</td></tr>
</table>

<h2>What is in the Excel file</h2>
<ul>
<li><b>Schedule</b> - passes grouped by day, ready to print.</li>
<li><b>All pass data</b> - every value, with filters.</li>
<li><b>Daily summary</b> - number of overpasses and contact time per day.</li>
<li><b>Pointing table</b> - azimuth and elevation by time (if ticked in step 3).</li>
<li><b>Satellites</b> - all orbit parameters from the TLE.</li>
<li><b>Read me</b> - what each column means.</li>
</ul>

<h2>How accurate is it?</h2>
<p>Within about 3 days of the TLE date, times are normally right to a few seconds. Two or more weeks
ahead they can be wrong by minutes, especially for low satellites. Magnetorquers do not change the orbit,
but thrusters and drag changes do. <b>Download a fresh TLE before an important pass.</b></p>
<p>For newly launched satellites, check that the catalog entry (for example "OBJECT J") is really
your satellite: names are often assigned weeks after launch.</p>
<p>Times ignore hills and buildings. If your horizon is blocked, set <b>Horizon</b> to 5 or 10 degrees.</p>
"""
