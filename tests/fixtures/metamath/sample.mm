$( minimal.mm -- sample Metamath database for pipeline testing. $)

$c wff |- $.

$v ph ps $.

wph $f wff ph $.
wps $f wff ps $.

wi $a wff ( ph -> ps ) $.

ax-1 $a |- ( ph -> ( ps -> ph ) ) $.

thm1 $p |- ( ph -> ph ) $= wph wph wi $.
