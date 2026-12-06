# Rectangle-zone appearance

Click a rectangle zone to open Drawing style. The zone controls are independent:

- **Zone fill** turns the interior fill on or off.
- **Fill color** sets the interior color independently of the drawing's line color.
- **Zone fill opacity** controls the fill's transparency.
- **Zone border** turns the four border lines on or off.
- **50% midpoint line** adds a dashed line halfway between the two anchor prices.

The midpoint uses the arithmetic price midpoint, including on logarithmic charts.
It uses the drawing's line color and width and remains visible when the border
is disabled. Fill controls are disabled while Zone fill is off; the chosen color
and opacity are preserved for when fill is enabled again.

Existing zones retain their current filled-and-bordered appearance; midpoint is
initially off. All appearance choices are saved with account drawing memory and
preserved on copy/duplicate. Hidden fills and borders do not prevent selection:
click inside the zone, and use Escape to deselect. Hovering over an unselected
zone continues to show the chart's price crosshair.
