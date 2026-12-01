# Run from the repo root:  vhs demo/demo.tape
Output demo/demo.gif
Set Shell "bash"
Set FontSize 15
Set Width 1200
Set Height 720
Set Padding 18
Set TypingSpeed 30ms
Set Theme "Dracula"

Hide
Type "source demo/env.sh"
Enter
Wait+Line@120s /^\$\s*$/
Show

Type "ls 'Night Drive stems'"
Enter
Sleep 1.5s
Type "alskit stems build 'Night Drive stems'"
Enter
Wait+Line@180s /^\$\s*$/
Sleep 4s
Type "clear; alskit mix run 'Night Drive.als'"
Enter
Wait+Line@60s /^\$\s*$/
Sleep 6s
