"""The chords of Ample Guitar SC, and how it fingers them."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .._settings import check_choice, check_number

ROOTS = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
CHORD_TYPES = (
    "Maj", "min", "7", "M7", "m7", "sus2", "sus4", "6", "5", "oct", "aug", "dim", "madd11", "sus2add11", "add9",
    "add9add11", "madd9add11", "6add11", "madd9", "m9", "add11", "m7add11", "M9", "M7b5", "M7add#11", "M7add13", "7#9",
    "7b5", "7b9", "7sus2", "7sus4", "9", "m11", "7add13", "dim7", "m6", "m7b5", "mM7", "aug7", "7add11", "6/9", "User",
)  # fmt: skip
FRETS = 22

Frets = tuple[int | None, ...]


@dataclass(frozen=True)
class Chord:
    """One of the 24 chords that the strummer plays.

    Ample Guitar SC fingers a chord in one of three positions along the neck, unless it has frets: those of the 6th
    string to the 1st, where None is a string that is not played. Those without a type of chord have the type "User".
    """

    root: str
    type: str
    frets: Frets | None = None
    position: int = 1

    @property
    def fingering(self) -> Frets:
        """The frets it is played on, of the 6th string to the 1st."""
        if self.frets is not None:
            check_frets(self.frets)
            return tuple(self.frets)
        check_choice("the root of a chord", self.root, ROOTS)
        check_choice("the type of a chord without frets", self.type, list(_FINGERINGS))
        check_number("the position of a chord", self.position, 1, 3, step=1)
        kept = _FINGERINGS[self.type][int(self.position) - 1].split()[ROOTS.index(self.root)]
        return tuple(None if fret == "x" else int(fret, 36) for fret in kept)


def check_frets(frets: Sequence[int | None]) -> None:
    if len(frets) != 6:
        raise ValueError(f"a chord has 6 frets, not {len(frets)}")
    for fret in frets:
        if fret is not None:
            check_number("a fret", fret, 0, FRETS, step=1)


# As Ample Guitar SC tells them when a chord is chosen: in each of the three positions, for the roots from C to B. The
# frets above 9 are letters. It plays the types that are missing as major chords.
_FINGERINGS = {
    "Maj": (
        "x32010 x43121 xx0232 xx1343 022100 133211 244322 320003 466544 x02220 x13331 x24442",
        "x35553 x46664 x57775 x68886 xx2454 xx3565 xx4676 320033 xx6898 577655 688766 799877",
        "8aa988 9bba99 accbaa bddcbb x79997 x8aaa8 x9bbb9 355433 xbdddb x079a9 xx8aba xx9bcb",
    ),
    "min": (
        "x35543 x42120 xx0231 xx1342 022000 133111 244222 355333 466444 x02210 x13321 x24432",
        "8aa888 x46654 x57765 x68876 xx2453 xx3564 xx4675 xx5786 xx6897 577555 688666 799777",
        "xxacdb 9bb999 accaaa bddbbb x79987 x8aa98 x9bba9 xaccba xbddcb x0a9a8 xx8ab9 xx9bca",
    ),
    "7": (
        "x32310 x4342x xx0212 xx1323 020100 131211 xx4320 320001 464544 x02020 x13131 x21202",
        "x35353 x46464 x57575 x68686 022130 xx3545 242322 353433 xx6878 x02223 686766 x24242",
        "8a8988 9b9a99 acabaa bdbcbb x79797 x8a8a8 x9b9b9 xx5767 xbdbdb 575655 xx8a9a 797877",
    ),
    "M7": (
        "x32000 x46564 xx0222 xx1333 022444 xx3210 xx4321 320002 xx6543 x02120 x13231 x21302",
        "x35453 xxba98 x57675 x68786 x79897 xx3555 xx4666 xx5432 xx6888 x02224 xx8765 x24342",
        "xxa987 xxbddd xxcba9 xxdcba 0x999b x8a9a8 x9bab9 xx5777 xbdcdb x07654 xx8aaa xx9876",
    ),
    "m7": (
        "x31313 x46600 xx0211 xx1322 022030 131111 xx4220 355363 464444 x02010 x13121 x20202",
        "x35343 x42424 x53535 x64646 055757 x86868 242222 353333 xb9b9b x02213 686666 x24232",
        "8a8888 x46454 x57565 x68676 0x998a x8a898 x97979 xa8a8a xbdbcb 575555 xx8a99 797777",
    ),
    "sus2": (
        "x30033 x4114x xx0230 xx1341 024400 xx3013 xx4674 300233 4xx344 x02200 x13311 x24422",
        "x35533 x46644 x57755 x68866 022452 xx3563 x9669x 300035 xx6896 x02455 xx8568 x2460x",
        "xxacda xxb89b xx09aa xxdabd x79977 x8aa88 x9bb99 xaccaa xbddbb x079a7 xx8ab8 xx9bc9",
    ),
    "sus4": (
        "x33011 x46674 xx0233 xx1344 022200 133311 244422 3x0013 4x1124 x02230 x13341 x24452",
        "x35563 9bbb99 xx0035 x68896 022455 xx3566 xx4607 330033 466644 x02235 688866 799977",
        "8aaa88 xxbdee x57785 bdddbb 0799a7 x8aab8 x9bbc9 355533 xx6899 577755 xx8abb xx9bcc",
    ),
    "6": (
        "x32055 x46666 x5420x xx1313 022120 100211 xx4646 320000 431111 x02222 x13031 x21102",
        "x35555 x4636x xx0202 x6858x 076600 xx3535 x9b8bx 320430 xx6868 x04670 x13333 x24444",
        "xxacac xxbdbd x57777 x68888 022424 x8aaaa x9bbbb xx5757 xbdddd x07979 xx8a8a xx9b9b",
    ),
    "5": (
        "x355xx x466xx xx023x x688xx 022xxx 133xxx 244xxx 355xxx 466xxx x022xx x133xx x244xx",
        "8aaxxx 9bbxxx x577xx xx134x x799xx x8aaxx x9bbxx xaccxx xbddxx 577xxx 688xxx 799xxx",
        "xxacdx xxx699 accxxx xxx8bb xx245x xx356x xx467x xx578x xx689x xx79ax xx8abx xx9bcx",
    ),
    "oct": (
        "x3x5xx x4x6xx x5x7xx xx1x4x 0x2xxx 1x3xxx 2x4xxx 3x5xxx 4x6xxx x0x2xx x1x3xx x2x4xx",
        "8xaxxx 9xbxxx axcxxx x6x8xx x7x9xx xx3x6x xx4x7x xx5x8x xx6x9x 5x7xxx 6x8xxx 7x9xxx",
        "xxaxdx xxbxex xxcxfx bxdxxx cxexxx x8xaxx x9xbxx xaxcxx xbxdxx xx7xax xx8xbx xx9xcx",
    ),
    "aug": (
        "x32114 x43225 xx0332 xx1003 032110 xx3221 xx4332 321003 xx6554 x03221 x10332 x21003",
        "xxa998 xxbaa9 xx0776 xx1443 xx2114 xx3225 xx4336 xx5447 xx6558 x07665 xx8776 xx9887",
        "xxaddc xxbaad xx0bba x65447 xx2554 xx3665 xx4776 xx5887 xx6998 x0baa9 xx8bba xx9ccb",
    ),
    "dim": (
        "x34542 x42020 xx0131 xx1242 xx2353 xx3101 xx4212 xx5323 xx6434 x0121x x1232x x2343x",
        "xxa878 x45653 x56764 x67875 0x5356 xx3464 xx4575 xx5686 xx6797 xx7545 xx8656 xx9767",
        "xxabdb xxb989 xx0a9a xxdbab x7898x x89a9x x9aba8 xabcbx xbcdcx x0a8a8 xx89b9 xx9aca",
    ),
    "madd11": (
        "x33041 x46670 xx0065 x6637x 077007 113314 24420x 330313 4x142x x02530 688869 x24430",
        "8aa86x 9x6970 xx0a85 x66876 022203 x88a98 204422 335536 446647 x07758 xddaex 7x0470",
        "xxaa8b 99bb9c xx0cad bbddbe 009985 dxadbx x99ba9 xaacba xbbdcb x0eeda xddfed 79997a",
    ),
    "sus2add11": (
        "x30031 x44144 xx0253 x66366 004200 135311 246422 330213 468644 x02430 x13541 x24420",
        "x35763 x46874 xx0985 x68a96 022202 133313 244424 355535 466646 x09700 68a866 x24652",
        "xxaa8a xxbb9b xx0cac xxddbd 009975 x8acb8 x99b99 xaacaa xbbdbb x0eeca 688868 79b977",
    ),
    "add9": (
        "x32030 x43141 xx0252 x65363 022102 xx3213 xx4324 320203 xx6546 x07600 xx8768 xx9879",
        "x32033 xxba9b x57770 x65066 024100 x87068 x98696 320005 xba8b8 x02420 xdcada 76460x",
        "xxa98a x4364x xx0bac xxdcbd x76474 x87585 x98b9x xx5435 xbadbx 577600 x1031x x21x22",
    ),
    "add9add11": (
        "x33030 x44141 x54030 x66363 002102 113213 224324 330203 446546 x00600 66353x x24640",
        "x33753 x44864 x55252 bb8a8x 006452 x88585 x99696 335435 xbb8b8 x00657 668768 77464x",
        "xxa96a 99686x aa7970 xxdc9d 00edce ddacax eebdbx xaa7a7 ggdfdx x009c9 xddada xeebeb",
    ),
    "madd9add11": (
        "x31031 x42642 x57060 x64864 0x7070 x8a096 2x4204 xx5315 xx6426 x0a7c0 64854x x24630",
        "8x0868 97b87x xx0a80 b9da9x 0x9075 x86a86 xx4105 xa8ca8 xb9db9 x0x708 xx8648 7x0600",
        "xxa86a xxb97b xx098d xxdb9d 0xx0ae dbfcbx x97b97 fdhedx geifex x0cgd0 xdbfdb xe0be0",
    ),
    "6add11": (
        "x33055 996666 x5400x bb8888 002424 11021x 24130x 320010 431121 x04630 x11031 x24140",
        "885555 986676 x54485 ba8898 006657 ddaaaa 22x646 330430 441111 x00979 663333 774444",
        "887980 9bbbbd aa7777 baadbx 00bdcx dcaaba edbbcb xaa7c0 48x648 577779 68888a 79999b",
    ),
    "madd9": (
        "x31033 x468x0 x57760 x6436x 024000 xx3113 xx4224 xx5335 xx6446 x02410 x13521 x2060x",
        "x30043 x42144 xx0760 x6337x 022002 135111 246222 357333 xx6306 x07500 xx8668 x24632",
        "xxa88a xxb99b xxcaac xxdbbd x74000 x86088 x9769x xa80ax xx6347 x07507 xdbadx 799779",
    ),
    "m9": (
        "x3133x x46800 x57560 x6466x 024030 x8688x x9799x xa8aax 46430x x05500 64656x x20222",
        "8a888a x42440 xx0560 bdbbbd 022032 131113 242224 353335 xb9bbx x02503 686668 797779",
        "xxa8ba 9b999b xx0ad0 b8bbbx x75770 135141 xx4254 xx5365 464446 x07587 xx8698 xx97a9",
    ),
    "add11": (
        "x33010 x44121 x54035 x66343 002100 113211 24430x 320013 44111x x00220 x11331 799800",
        "x33553 x44664 x55775 x66886 006454 x88565 x99676 335433 446544 557655 668766 779877",
        "88a988 99ba99 aacbaa bbdcbb 007997 x88aa8 x99bb9 xaa787 xbb898 x009a9 xddaba xeebcb",
    ),
    "M9": (
        "x35430 x4354x x54220 x63333 021102 1x2213 2x3324 3x4435 4x5546 x02424 x10211 x21322",
        "879787 98a898 x54655 x65766 x74444 xx3253 xx4364 xa7777 xb8888 x06657 6x7768 7x8879",
        "xxa9ca xxbadb a9c9a9 badaba x76877 x87988 x98a99 xa9baa xbacbb x09999 xx87a8 xx98b9",
    ),
    "M7b5": (
        "x3445x x4556x xx0122 xx1233 01214x xx3200 xx4311 xx5422 xx6533 x01224 x1223x x2334x",
        "8x997x 9xaa8x xx0b99 xxdcaa x7889x xx3455 xx4566 xx5677 xx6788 xx7644 6x775x 7x886x",
        "xxa977 xxba88 axbb9x bxccax 0x899b xxfecc x98ab8 xa9bc9 xbacda x0bdab xx8755 xx9866",
    ),
    "M7add#11": (
        "x35470 x43113 x57674 x65335 066300 133200 24331x 35460x 431133 x06640 6807a0 x24341",
        "8a997x x46563 acbb9x bd00ax 0b8800 x87500 x9bab8 xa0b09 466533 x0b890 6x0aa0 79886x",
        "8x9b80 9xac9d axbdae bc00ba 0eddbx x8a9a7 x9aab9 xacbc9 xbdcda x0edeb 68775x xedbbd",
    ),
    "M7add13": (
        "x32203 x43311 x54605 x6553x 0bb8c0 x877a0 2x334x 324000 4x556x x02122 x13233 x24344",
        "x32005 x43566 x57677 x68788 0x6647 x8a9aa x9886x xa9770 xbaa8x x06670 x13035 798896",
        "xxa9a7 xxbab8 xxcbc9 xxdcda 079899 xxfefc x9babb xa9bc0 xbdcdd x0bb9c 6x7785 xeddbx",
    ),
    "7#9": (
        "x3234x x4345x x54211 xx1022 020133 xx3244 212222 320331 434444 545555 x1012x x2123x",
        "878888 989999 a9aaaa x6567x x7678x x8789x xx4355 xx5466 xx6577 xx7688 656666 767777",
        "xxa9bb xxbacc xxcbdd babbbb cbcccc dcdddd x989ax xa9abx xbabcx xcbcdx xx8799 xx98aa",
    ),
    "7b5": (
        "x3435x x4546x xx0112 xx1223 xx2334 xx3445 xx4556 3x342x 4x0112 x01223 x1213x x2324x",
        "8x897x 9x9a8x x5657x x6768x 0x6756 x878a7 x98978 xx5667 4x453x x0564x 6x675x 7x786x",
        "xxabbc xxbccd axab9x x67889 x7879x x898ax x9a9bx xabacx xx6778 xx7889 xx899a xx9aab",
    ),
    "7b9": (
        "x32323 x43434 x54545 xx1020 xx2131 1x1212 2x2323 320101 401112 x02323 x10101 x21212",
        "8x8989 9x9a9a axabab x65656 x7676x x8787x x9898x xx5464 xx6575 xx7686 6x6767 7x7878",
        "xxa9b9 xxbaca xxcbdb xxdcec 0x9a9a dxabab exbcbc xa9a9x xbabax xcbcbx xx8797 xx98a8",
    ),
    "7sus2": (
        "x30313 x46444 xx0210 xx1321 0x4430 13304x 2x2120 300031 4x4342 x02000 x13111 x24222",
        "x35336 x46647 x57555 x68666 022432 xx3543 xx4654 xx5765 xx6876 x05453 6x6564 7x7675",
        "xxacba xxbdcb x57758 x68869 099777 x8a888 x9b999 xacaaa xb8bbb x09987 xx8a98 xx9ba9",
    ),
    "7sus4": (
        "x3331x x4442x x55533 x66646 020200 131311 xx4420 330011 441122 x02030 x13344 x24200",
        "x35363 x46474 x57585 x68696 xx2435 xx3546 xx4657 xx5768 464644 x07780 68889x x24455",
        "8a8a88 9b9b99 acacaa bdbdbb x797a7 x8a8b8 x9bbcc xacada xx6879 xx798a xx8a9b 797977",
    ),
    "9": (
        "x32333 x43444 x54555 xx1021 xx2132 131213 242324 353435 464546 x02423 x10111 x21222",
        "8x875x 9x986x acabac x65666 076777 xx3243 xx4354 xx5465 xx6576 xx7687 6x653x 7x764x",
        "8a898a 9x9a9b xx0bdc bxba8x 0xcb9x x87888 x98999 xa9aaa xbabbb x0bccc 6x6768 7x7879",
    ),
    "m11": (
        "x31311 x44100 xx0563 x64644 055200 x86866 xx4200 xa8a88 xb9b99 x05530 x11121 x20200",
        "868866 x42422 xx0a88 b9bb99 02523x dbddbb x97600 313311 424422 x05535 646644 x24230",
        "x33546 979977 x53533 x66879 xx2035 x88a9b 202202 xaacbd xbbb0x x00213 x11324 797700",
    ),
    "dim7": (
        "x31212 x42323 xx0101 xx1212 012020 12313x 2x1212 xx5320 456464 x01212 x12323 x2313x",
        "8x787x 9x8989 xx0464 x64545 xx2323 xx3434 xx4545 xx5656 xx6767 567575 678686 789797",
        "xxabab xxbcbc xx0a97 bcabax 0x5656 x86767 x97878 xa8989 xb9a9a xx7878 xx8989 xx9a9a",
    ),
    "m6": (
        "x31213 x42324 xx0201 xx1312 022020 133131 244242 xx5330 466464 x02212 x13323 x2413x",
        "8x788x 9x899x x53435 x64546 xx2423 xx3534 xx4645 xx5756 xx6867 577575 688686 799797",
        "xxacab xxbdbc ax9aax bxabbx x75657 x86768 x97879 xa898a xb9a9b xx7978 xx8a89 xx9b9a",
    ),
    "m7b5": (
        "x3434x x4545x xx0111 xx1222 xx2333 xx3444 2x221x 3x332x 4x443x x0101x x1212x x2323x",
        "8x887x 97968x x5656x x6767x x7878x x86867 xx4555 xx5666 xx6777 x0554x 6x665x 7x776x",
        "xxabbb xxbccc axaa9x bxbbax 0a898a x8989x x9a9ax xababx xbcbcx xx7888 xx8999 xx9aaa",
    ),
    "mM7": (
        "x31003 x4211x xx0221 xx1332 xx2443 132111 243222 354333 465444 x02110 x13221 x24332",
        "x35443 x46554 x5766x x6877x x7544x 133554 xx4665 xx5776 xx6887 xx7998 xx8665 xx9776",
        "xxa887 9ba999 acbaaa bdcbbb x79887 x8a998 x9baa9 xacbba xbdccb x0a99x xx8aa9 xx9bba",
    ),
    "aug7": (
        "x32314 x43425 xx0312 xx1423 0x2534 1x1221 2x2332 3x1001 4x2112 x03021 x14132 x21203",
        "x36354 x47465 x58576 x69687 0xa798 xx3645 xx4756 xx5867 xx6978 x05665 6x677x x25243",
        "8x899x 9x9aax axabbx bxbccx 0xcddx x8b8a9 x9c9ba xa986x xbebdx x0ba89 xx8b9a 7x788x",
    ),
    "7add11": (
        "x33353 x44464 x55575 x66686 022234 111211 244300 320011 466522 x00023 x11131 x24240",
        "888988 999a99 aaabaa bbbcbb 0x7797 111215 222326 333437 444544 x07633 688744 799855",
        "8aa966 9bba77 accb88 bddc99 cb99aa x888a8 x999b9 xaaaca xbbbdb 55565x 666766 777877",
    ),
    "6/9": (
        "x32233 x43344 x54200 x68068 022122 130233 21112x 32223x 43334x x02422 x10011 x21122",
        "x32035 x46866 x54455 x65566 x76677 x87788 244344 355455 466566 577677 65556x 799899",
        "xxa9aa xxbabb xxcbcc b88888 099999 daaaaa x98899 xa99aa xbaabb xcbbcc xdccdd xeddee",
    ),
}
