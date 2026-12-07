AF = "dz ao bj bw bf bi cv cm cf td km cg cd ci dj eg gq er sz et ga gm gh gn gw ke ls lr ly mg mw ml mr mu ma mz na ne ng rw st sn sc sl so za ss sd tz tg tn ug zm zw re yt sh eh".split()
EU = "al ad at by be ba bg hr cy cz dk ee fo fi fr de gi gr gg hu is ie im it je xk lv li lt lu mt md mc me nl mk no pl pt ro ru sm rs sk si es se ch ua gb va ax gl".split()
AS = "af am az bh bd bt bn kh cn ge hk in id ir iq il jo kz kw kg la lb mo my mv mn mm np kp om pk ps ph qa sa sg kr lk sy tw tj th tl tr tm ae uz vn ye".split()
NA = "ag bs bb bz ca cr cu dm do sv gd gt ht hn jm mx ni pa kn lc vc tt us pr vi ky bm aw cw sx tc vg gp mq bl mf pm bq ms ai".split()
SA = "ar bo br cl co ec gy py pe sr uy ve gf fk".split()
OC = "au fj ki mh fm nr nz pw pg ws sb to tv vu nc pf gu mp as ck nu".split()
REGION = {}
for name, codes in (("Africa", AF), ("Europe", EU), ("Asia", AS), ("North America", NA), ("South America", SA), ("Oceania", OC)):
    for c in codes:
        REGION[c] = name
