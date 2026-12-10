"""Kaomoji names and section keywords in Portuguese, French, German and Italian.

Spanish and English live next to each kaomoji in extras.py. Symbols keep Spanish names and their
Unicode (English) names; here they only get the words of their category, so "flèche" or "Pfeil"
still finds the arrows.
"""

from __future__ import annotations

LANGS = ("pt", "fr", "de", "it")

# Words of each category (by its Spanish title): pt | fr | de | it
GROUP_WORDS = {
    # kaomoji
    "Alegría": "feliz alegre sorriso alegria | heureux joie sourire content | fröhlich glücklich lächeln freude | felice gioia sorriso allegro",
    "Amor": "amor carinho coração apaixonado abraço beijo | amour câlin cœur amoureux bisou | liebe herz verliebt umarmung kuss | amore cuore innamorato abbraccio bacio",
    "Vergüenza": "vergonha tímido corado | gêne timide rougir honte | verlegen schüchtern erröten scham | imbarazzo timido arrossire vergogna",
    "Tristeza": "triste chorar lágrimas tristeza | triste pleurer larmes tristesse | traurig weinen tränen trauer | triste piangere lacrime tristezza",
    "Enojo": "bravo irritado raiva fúria | fâché colère rage furieux | wütend ärger zorn sauer | arrabbiato rabbia furia ira",
    "Sorpresa": "surpresa espanto nervoso medo | surprise choc nerveux peur | überrascht schock nervös angst | sorpresa stupore nervoso paura",
    "Dudas": "dúvida não sei sei lá | doute sais pas bof | zweifel weiß nicht egal | dubbio boh non so",
    "Saludos": "olá oi tchau saudação | salut bonjour au revoir coucou | hallo hi tschüss gruß | ciao salve saluto arrivederci",
    "Acción": "ação | action | aktion | azione",
    "Animales": "animal bicho | animal | tier | animale",
    # symbols
    "Flechas": "seta | flèche | pfeil | freccia",
    "Matemáticas": "matemática | mathématiques maths | mathematik mathe | matematica",
    "Números": "número | nombre chiffre | zahl ziffer | numero",
    "Monedas": "moeda dinheiro | monnaie argent devise | währung geld | valuta moneta soldi",
    "Puntuación": "pontuação aspas | ponctuation guillemets | satzzeichen anführungszeichen | punteggiatura virgolette",
    "Letras": "letra acento | lettre accent | buchstabe akzent | lettera accento",
    "Signos": "sinal símbolo | signe symbole | zeichen symbol | segno simbolo",
    "Formas": "forma | forme | form | forma",
    "Adornos": "enfeite decoração estrela flor | ornement décoration étoile fleur | verzierung deko stern blume | ornamento decorazione stella fiore",
    "Cajas": "caixa linha moldura | cadre ligne boîte | rahmen linie kasten | cornice linea riquadro",
    "Griego": "grego | grec | griechisch | greco",
}

# English name of the kaomoji = pt | fr | de | it
_NAMES = """
happy face = cara feliz | visage heureux | fröhliches Gesicht | faccina felice
big smile = sorrisão | grand sourire | breites Lächeln | grande sorriso
celebrating = comemorando | qui fête | feiernd | festeggiando
very happy = muito feliz | très heureux | sehr glücklich | felicissimo
cheering = braços para cima | qui acclame | jubelnd | esultante
smile with flower = sorriso com flor | sourire avec fleur | Lächeln mit Blume | sorriso con fiore
excited = empolgado | excité | aufgeregt | entusiasta
yay = oba | youpi | juhu | evviva
arms up = braços erguidos | bras en l'air | Arme hoch | braccia in alto
simple smile = sorriso simples | sourire simple | einfaches Lächeln | sorriso semplice
blushing happy = feliz corado | heureux qui rougit | glücklich errötet | felice arrossito
starry eyes = olhos de estrela | yeux étoilés | Sternenaugen | occhi stellati
ecstatic = eufórico | euphorique | überglücklich | euforico
enjoying = curtindo | qui savoure | genießend | che si gode
open smile = sorriso aberto | sourire ouvert | offenes Lächeln | sorriso aperto
rosy joy = alegria corada | joie rosée | rosige Freude | gioia rosata
cheeky smile = sorriso maroto | sourire espiègle | freches Lächeln | sorriso sfacciato
gentle smile = sorriso tranquilo | sourire doux | sanftes Lächeln | sorriso tranquillo
content = contente | content | zufrieden | contento
cheerful = alegre | joyeux | fröhlich | allegro
giggle = risadinha | petit rire | Kichern | risatina
squeal = gritinho de alegria | petit cri de joie | Freudenquietschen | gridolino di gioia
laughing = rindo | qui rit | lachend | che ride
shout of joy = grito de alegria | cri de joie | Freudenschrei | grido di gioia
throwing sparkles = jogando brilhos | qui lance des paillettes | Glitzer werfend | lancia brillantini
energetic = cheio de energia | plein d'énergie | voller Energie | pieno di energia
sweet smile = sorriso doce | sourire tendre | süßes Lächeln | sorriso dolce
smile = sorriso | sourire | Lächeln | sorriso
dazzled = deslumbrado | ébloui | geblendet | abbagliato
hurray = hurra | hourra | hurra | urrà
happy with open arms = feliz de braços abertos | heureux bras ouverts | glücklich mit offenen Armen | felice a braccia aperte
bursting with joy = explosão de alegria | explosion de joie | vor Freude platzend | esplosione di gioia
pleased = satisfeito | ravi | erfreut | soddisfatto
relaxed laugh = risada relaxada | rire détendu | entspanntes Lachen | risata rilassata
smug grin = sorriso convencido | sourire suffisant | selbstgefälliges Grinsen | ghigno compiaciuto
happy wiggle = feliz se mexendo | trémoussement joyeux | fröhliches Wackeln | felice che si dimena
satisfied smile = sorriso satisfeito | sourire satisfait | zufriedenes Lächeln | sorriso soddisfatto
delighted = encantado | enchanté | entzückt | deliziato
wide-eyed smile = sorriso de olhos arregalados | sourire aux yeux grands ouverts | Lächeln mit großen Augen | sorriso a occhi spalancati
little smile = sorrisinho | petit sourire | kleines Lächeln | sorrisetto
sparkling eyes = olhos brilhantes | yeux pétillants | funkelnde Augen | occhi scintillanti
jumping for joy = pulando de alegria | qui saute de joie | Freudensprung | che salta di gioia
spreading joy = espalhando alegria | qui répand la joie | Freude verbreitend | che diffonde gioia
in love = apaixonado | amoureux | verliebt | innamorato
heart eyes = olhos de coração | yeux en cœur | Herzaugen | occhi a cuore
sending love = mandando amor | qui envoie de l'amour | Liebe sendend | che manda amore
kiss = beijo | bisou | Kuss | bacio
dreamy love = sonhando com amor | amour rêveur | verträumte Liebe | amore sognante
affection = carinho | tendresse | Zuneigung | affetto
sweet heart = coração meigo | cœur tendre | süßes Herz | cuore dolce
tenderness = ternura | tendresse | Zärtlichkeit | tenerezza
madly in love = louco de amor | fou amoureux | wahnsinnig verliebt | pazzo d'amore
couple kiss = beijo de casal | baiser de couple | Pärchenkuss | bacio di coppia
blowing a kiss = mandando um beijo | qui envoie un bisou | Kusshand | bacio volante
kissy face = pedindo um beijo | bouche en cœur | Kussmund | faccina da bacio
happy couple = casal feliz | couple heureux | glückliches Paar | coppia felice
little kiss = beijinho | petit bisou | Küsschen | bacino
adorable = adorável | adorable | zuckersüß | adorabile
shy kiss = beijo tímido | bisou timide | schüchterner Kuss | bacio timido
lovestruck = flechado | coup de foudre | verknallt | colpo di fulmine
blushing love = amor corado | amour rougissant | errötende Liebe | amore arrossito
cheek kiss = beijo na bochecha | bisou sur la joue | Wangenkuss | bacio sulla guancia
heart = coração | cœur | Herz | cuore
love with flower = amor com flor | amour avec fleur | Liebe mit Blume | amore con fiore
love you = te amo | je t'aime | hab dich lieb | ti voglio bene
calm love = amor tranquilo | amour paisible | ruhige Liebe | amore tranquillo
sending a heart = mandando um coração | qui envoie un cœur | Herz sendend | che manda un cuore
thinking of you = pensando em você | je pense à toi | denke an dich | ti penso
loving gaze = olhar apaixonado | regard amoureux | verliebter Blick | sguardo innamorato
hug = abraço | câlin | Umarmung | abbraccio
excited hug = abraço animado | câlin enthousiaste | stürmische Umarmung | abbraccio entusiasta
gentle hug = abraço suave | câlin doux | sanfte Umarmung | abbraccio dolce
coming for a hug = vem um abraço | j'arrive pour un câlin | komm her zum Umarmen | arriva un abbraccio
sparkly hug = abraço brilhante | câlin pailleté | glitzernde Umarmung | abbraccio scintillante
warm hug = abraço caloroso | câlin chaleureux | warme Umarmung | abbraccio caloroso
comforting = consolando | qui console | tröstend | che consola
melting with love = derretido de amor | fondu d'amour | dahinschmelzend | sciolto d'amore
shy laugh = risada tímida | rire timide | schüchternes Lachen | risata timida
hiding face = escondendo o rosto | qui cache son visage | Gesicht verbergend | che si copre il viso
very flustered = muito corado | tout rouge | ganz verlegen | tutto rosso
embarrassed = envergonhado | gêné | verlegen | imbarazzato
blushing = corado | qui rougit | errötend | arrossito
bashful = acanhado | timide | schüchtern | impacciato
hiding = escondendo-se | qui se cache | versteckt sich | che si nasconde
shy = tímido | timide | schüchtern | timido
ashamed = envergonhado de cabeça baixa | honteux | beschämt | vergognoso
covering up = se cobrindo | qui se couvre | sich bedeckend | che si copre
flushed = vermelho | tout rouge | knallrot | paonazzo
shyness = timidez | timidité | Schüchternheit | timidezza
blush = rubor | rougeur | Erröten | rossore
rosy cheeks = bochechas coradas | joues roses | rosige Wangen | guance rosse
shy and cute = tímido e fofo | timide et mignon | schüchtern und süß | timido e tenero
scratching head = coçando a cabeça | qui se gratte la tête | Kopf kratzend | che si gratta la testa
nervous laugh = risada nervosa | rire nerveux | nervöses Lachen | risata nervosa
sweat drop = gota de suor | goutte de sueur | Schweißtropfen | goccia di sudore
scratching = coçando | qui se gratte | kratzend | che si gratta
squeezed eyes = olhos apertados | yeux plissés | zusammengekniffene Augen | occhi strizzati
so embarrassing = que vergonha | trop gênant | wie peinlich | che imbarazzo
very embarrassed = muito envergonhado | très gêné | sehr verlegen | molto imbarazzato
flustered = atrapalhado | troublé | verwirrt verlegen | agitato
oops = opa | oups | hoppla | ops
hehe = hehe | héhé | hehe | ehehe
crying = chorando | qui pleure | weinend | che piange
sobbing = soluçando | sanglots | schluchzend | singhiozzando
sad = triste | triste | traurig | triste
tears = lágrimas | larmes | Tränen | lacrime
pouting tears = beicinho com lágrimas | moue en larmes | Schmollmund mit Tränen | broncio in lacrime
wiping tears = enxugando as lágrimas | qui essuie ses larmes | Tränen wischend | che si asciuga le lacrime
crying rivers = chorando rios | qui pleure des rivières | Ströme von Tränen | piange a fiumi
disappointed = decepcionado | déçu | enttäuscht | deluso
gloomy = deprimido | morose | bedrückt | cupo
wailing = choro desesperado | lamentation | jammernd | disperato
simple tears = lágrimas simples | larmes simples | einfache Tränen | lacrime semplici
teary = lacrimejando | larmoyant | den Tränen nah | lacrimoso
bawling = berrando | qui braille | heulend | che frigna
heartbroken = de coração partido | cœur brisé | untröstlich | col cuore spezzato
dejected = desanimado | abattu | niedergeschlagen | abbattuto
downcast = cabisbaixo | tête basse | geknickt | a testa bassa
tantrum crying = birra | caprice en pleurs | Wutweinen | capriccio
resigned = resignado | résigné | resigniert | rassegnato
despairing = desesperado | désespéré | verzweifelt | disperato
worried = preocupado | inquiet | besorgt | preoccupato
sorry = sentido | désolé | tut mir leid | dispiaciuto
weeping = soluço | qui sanglote | weinend schluchzend | che singhiozza
pouting = beicinho | moue | Schmollmund | broncio
crying buckets = chorando baldes | pleurer à chaudes larmes | Rotz und Wasser heulen | piange a dirotto
streaming tears = lágrimas escorrendo | larmes qui coulent | strömende Tränen | lacrime a fiotti
distressed = aflito | affligé | bekümmert | afflitto
timid = receoso | craintif | ängstlich | intimorito
pain = dor | douleur | Schmerz | dolore
sad crying = chorando triste | pleurs tristes | trauriges Weinen | pianto triste
blank = em branco | vide | leer | vuoto
sad and thoughtful = triste e pensativo | triste et pensif | traurig und nachdenklich | triste e pensieroso
furious = furioso | furieux | wütend | furioso
rage = raiva | rage | Zorn | rabbia
raging = explodindo de raiva | enragé | rasend | infuriato
yelling = gritando | qui crie | schreiend | che urla
indignant = indignado | indigné | empört | indignato
side-eye = olhar de canto | regard en coin | Seitenblick | occhiata storta
look of disapproval = olhar de desaprovação | regard désapprobateur | missbilligender Blick | sguardo di disapprovazione
annoyed = irritado | agacé | genervt | infastidito
total fury = fúria total | fureur totale | totale Wut | furia totale
angry glare = olhar furioso | regard furieux | wütender Blick | sguardo furioso
enraged = enfurecido | enragé | aufgebracht | inferocito
gritting teeth = rangendo os dentes | qui grince des dents | Zähne knirschend | digrignando i denti
death stare = olhar mortal | regard qui tue | Todesblick | sguardo assassino
irritated = chateado | irrité | gereizt | irritato
grumpy = rabugento | grognon | mürrisch | brontolone
grumbling = resmungando | qui ronchonne | grummelnd | che borbotta
sulking = emburrado | qui boude | schmollend | imbronciato
tantrum = birra | crise | Wutanfall | capriccio
rude gesture = gesto rude | geste grossier | unhöfliche Geste | gesto volgare
enough = chega | ça suffit | es reicht | basta
seething = fervendo de raiva | qui bout de rage | kochend vor Wut | che ribolle
clenched teeth = dentes cerrados | dents serrées | zusammengebissene Zähne | denti stretti
about to explode = prestes a explodir | sur le point d'exploser | kurz vorm Explodieren | sta per esplodere
suspicious = desconfiado | méfiant | misstrauisch | sospettoso
frown = cara fechada | froncement | Stirnrunzeln | cipiglio
wrath = ira | courroux | Groll | ira
evil = malvado | maléfique | böse | malvagio
astonished = pasmado | stupéfait | erstaunt | sbalordito
surprised = surpreso | surpris | überrascht | sorpreso
shocked = em choque | choqué | schockiert | scioccato
nervous = nervoso | nerveux | nervös | nervoso
awkward = sem graça | gêné | unbeholfen | imbarazzato
sweating = suando | qui transpire | schwitzend | sudato
jaw drop = boquiaberto | bouche bée | Kinnlade runter | a bocca aperta
amazed = impressionado | émerveillé | verblüfft | stupito
scared = assustado | effrayé | verängstigt | spaventato
dazed = atordoado | hébété | benommen | stordito
horrified = horrorizado | horrifié | entsetzt | inorridito
startled = sobressaltado | sursaut | aufgeschreckt | trasalito
what = quê | quoi | was | cosa
stunned = atônito | sidéré | fassungslos | attonito
alarmed = alarmado | alarmé | alarmiert | allarmato
incredulous = incrédulo | incrédule | ungläubig | incredulo
eyes wide = olhos arregalados | yeux écarquillés | große Augen | occhi sgranati
gaping = embasbacado | bouche bée | gaffend | a bocca spalancata
panic = pânico | panique | Panik | panico
terror = terror | terreur | Entsetzen | terrore
trembling with fear = tremendo de medo | qui tremble de peur | vor Angst zitternd | tremante di paura
whoa = uau | waouh | wow | caspita
dismayed = consternado | consterné | bestürzt | costernato
dumbfounded = estupefato | abasourdi | verdutzt | allibito
one big eye = um olho maior | un œil plus grand | ein großes Auge | un occhio più grande
worried surprise = surpresa preocupada | surprise inquiète | besorgte Überraschung | sorpresa preoccupata
shrug = dar de ombros | haussement d'épaules | Schulterzucken | alzata di spalle
no idea = não faço ideia | aucune idée | keine Ahnung | non ne ho idea
oh well = fazer o quê | tant pis | na ja | pazienza
whatever = tanto faz | peu importe | egal | fa lo stesso
confused = confuso | confus | verwirrt | confuso
thinking = pensando | qui réfléchit | nachdenkend | che pensa
puzzled = intrigado | perplexe | ratlos | perplesso
sigh = suspiro | soupir | Seufzer | sospiro
seriously = sério | sérieusement | ernsthaft | sul serio
I give up = desisto | j'abandonne | ich gebe auf | mi arrendo
resigned smile = sorriso resignado | sourire résigné | resigniertes Lächeln | sorriso rassegnato
clueless shrug = não faço ideia, confuso | haussement perdu | ratloses Schulterzucken | alzata di spalle confusa
dizzy = tonto | étourdi | schwindelig | stordito
what? = o quê? | quoi ? | was? | cosa?
confused stare = olhos desencontrados | regard perplexe | verwirrter Blick | sguardo confuso
smirk = sorriso irônico | sourire en coin | süffisantes Grinsen | sorrisetto
unsure = em dúvida | pas sûr | unsicher | incerto
fed up = de saco cheio | ras-le-bol | genervt satt | stufo
facepalm = mão na testa | facepalm | Facepalm | facepalm
speechless = sem palavras | sans voix | sprachlos | senza parole
hesitant = hesitante | hésitant | zögernd | esitante
smug = convencido | suffisant | selbstzufrieden | compiaciuto
displeased = descontente | mécontent | unzufrieden | scontento
whistling = assobiando | qui siffle | pfeifend | che fischietta
uncomfortable = desconfortável | mal à l'aise | unbehaglich | a disagio
bored = entediado | qui s'ennuie | gelangweilt | annoiato
expressionless = sem expressão | inexpressif | ausdruckslos | inespressivo
why = por quê | pourquoi | warum | perché
hi = oi | salut | hi | ciao
waving = acenando | qui fait signe | winkend | che saluta
shy hello = oi tímido | salut timide | schüchternes Hallo | ciao timido
bye = tchau | au revoir | tschüss | ciao ciao
see you = até mais | à plus | bis dann | ci vediamo
hey = e aí | hé | hey | ehi
good morning = bom dia | bonjour | guten Morgen | buongiorno
bow = reverência | révérence | Verbeugung | inchino
wink = piscadinha | clin d'œil | Zwinkern | occhiolino
simple hi = oi simples | salut simple | einfaches Hallo | ciao semplice
cheerful wave = aceno alegre | salut joyeux | fröhliches Winken | saluto allegro
shy bye = tchau tímido | au revoir timide | schüchternes Tschüss | ciao timido
hey there = olá, olá | coucou | hallöchen | ehilà
goodbye kiss = despedida com beijo | bisou d'au revoir | Abschiedskuss | bacio d'addio
wink and wave = piscadinha e aceno | clin d'œil et salut | Zwinkern und Winken | occhiolino e saluto
hey! = ei! | hé ! | hey! | ehi!
salute = continência | salut militaire | Salut | saluto militare
deep bow = reverência profunda | profonde révérence | tiefe Verbeugung | inchino profondo
bowing = inclinando-se | qui s'incline | verneigend | che si inchina
palms together = mãos juntas | mains jointes | gefaltete Hände | mani giunte
high five = toca aqui | tope là | High five | batti cinque
flower wave = oi com flor | salut fleuri | Winken mit Blume | saluto con fiore
excited hello = oi animado | salut enthousiaste | aufgeregtes Hallo | ciao entusiasta
hiya = oizinho | coucou | hallo | ciao a tutti
soft hello = oi suave | salut doux | sanftes Hallo | ciao dolce
bye-bye = tchauzinho | bye-bye | tschüssi | ciao ciao
wink with star = piscadinha com estrela | clin d'œil étoilé | Zwinkern mit Stern | occhiolino con stella
ready = pronto | prêt | bereit | pronto
see you later = até logo | à plus tard | bis später | a dopo
howdy = e aí, beleza | salut tout le monde | grüß dich | salve
table flip = virar a mesa | renverser la table | Tisch umwerfen | ribaltare il tavolo
put the table back = arrumar a mesa | remettre la table | Tisch wieder hinstellen | rimettere a posto il tavolo
double table flip = virar duas mesas | renverser deux tables | zwei Tische umwerfen | ribaltare due tavoli
angry table flip = virar a mesa com fúria | renverser la table de rage | wütend Tisch umwerfen | ribaltare il tavolo con furia
serious table flip = virar a mesa sério | renverser la table sérieusement | ernst Tisch umwerfen | ribaltare il tavolo serio
ready to fight = pronto para brigar | prêt à se battre | kampfbereit | pronto a combattere
put 'em up = em guarda | en garde | Fäuste hoch | in guardia
let's go = vamos lá | c'est parti | los geht's | andiamo
determined = decidido | déterminé | entschlossen | determinato
flexing = mostrando força | qui montre ses muscles | Muskeln zeigen | che mostra i muscoli
deal with it = de óculos escuros | avec lunettes de soleil | mit Sonnenbrille | con occhiali da sole
putting on sunglasses = colocando os óculos | qui met ses lunettes | Sonnenbrille aufsetzen | mettendo gli occhiali
dancing = dançando | qui danse | tanzend | che balla
dance with music = dança com música | danse en musique | Tanz mit Musik | ballo con musica
side dance = dança de lado | danse sur le côté | Seitentanz | ballo di lato
little dance = dancinha | petite danse | Tänzchen | balletto
little dance the other way = dancinha para o outro lado | petite danse de l'autre côté | Tänzchen andersrum | balletto dall'altra parte
party with shades = festa de óculos | fête avec lunettes | Party mit Sonnenbrille | festa con occhiali
whistling a tune = assobiando uma música | qui sifflote un air | Melodie pfeifend | fischiettando un motivo
singing = cantando | qui chante | singend | che canta
sleeping = dormindo | qui dort | schlafend | che dorme
nap = soneca | sieste | Nickerchen | pisolino
lying down = deitado | allongé | liegend | sdraiato
chilling on the floor = relaxando no chão | détente par terre | auf dem Boden chillen | rilassato a terra
taking notes = tomando notas | qui prend des notes | Notizen machend | che prende appunti
writing = escrevendo | qui écrit | schreibend | che scrive
yummy = delícia | miam | lecker | gnam
savoring = saboreando | qui savoure | genießend schmeckend | che assapora
skewer = espetinho | brochette | Spieß | spiedino
birthday cake = bolo de aniversário | gâteau d'anniversaire | Geburtstagstorte | torta di compleanno
throwing a ball = jogando uma bola | qui lance une balle | Ball werfend | che lancia una palla
casting magic = lançando magia | qui lance un sort | zaubernd | che lancia una magia
magic wand = varinha mágica | baguette magique | Zauberstab | bacchetta magica
running away = fugindo | qui s'enfuit | wegrennend | che scappa
running = correndo | qui court | rennend | che corre
pointing = apontando | qui pointe | zeigend | che indica
pointing left = apontando para a esquerda | qui pointe à gauche | nach links zeigend | che indica a sinistra
having tea = tomando chá | qui boit du thé | Tee trinkend | che beve il tè
cat = gato | chat | Katze | gatto
kitten = gatinho | chaton | Kätzchen | gattino
curious cat = gatinho curioso | chat curieux | neugierige Katze | gatto curioso
happy cat = gato feliz | chat heureux | glückliche Katze | gatto felice
sly cat = gato esperto | chat rusé | schlaue Katze | gatto furbo
mischievous cat = gato travesso | chat espiègle | freche Katze | gatto birichino
content kitty = gatinho contente | chaton content | zufriedenes Kätzchen | gattino contento
sitting cat = gato sentado | chat assis | sitzende Katze | gatto seduto
bear = urso | ours | Bär | orso
determined bear = urso decidido | ours déterminé | entschlossener Bär | orso determinato
happy bear = urso feliz | ours heureux | glücklicher Bär | orso felice
bear hug = abraço de urso | câlin d'ours | Bärenumarmung | abbraccio da orso
teddy bear = ursinho | nounours | Teddybär | orsetto
sleepy bear = urso sonolento | ours endormi | müder Bär | orso assonnato
dog = cachorro | chien | Hund | cane
puppy = cachorrinho | chiot | Welpe | cagnolino
cute puppy = cachorrinho fofo | chiot mignon | süßer Welpe | cucciolo tenero
floppy-eared dog = cachorro de orelhas caídas | chien aux oreilles tombantes | Hund mit Schlappohren | cane dalle orecchie cadenti
little pup = filhotinho | petit chiot | kleiner Welpe | cucciolino
bird = passarinho | oiseau | Vogel | uccellino
round bird = passarinho redondo | oiseau rond | runder Vogel | uccellino tondo
bunny = coelhinho | lapin | Häschen | coniglietto
bunny with flower = coelhinho com flor | lapin avec fleur | Häschen mit Blume | coniglietto con fiore
fish = peixe | poisson | Fisch | pesce
swimming fish = peixe nadando | poisson qui nage | schwimmender Fisch | pesce che nuota
fish bones = espinha de peixe | arêtes de poisson | Fischgräten | lisca di pesce
squid = lula | calmar | Tintenfisch | calamaro
snake = cobra | serpent | Schlange | serpente
mouse = rato | souris | Maus | topo
crab = caranguejo | crabe | Krabbe | granchio
monkey = macaco | singe | Affe | scimmia
owl = coruja | hibou | Eule | gufo
panda = panda | panda | Panda | panda
"""

NAMES: dict[str, tuple[str, ...]] = {}
for _line in _NAMES.strip().splitlines():
    _en, _, _rest = _line.partition(" = ")
    NAMES[_en] = tuple(part.strip() for part in _rest.split("|"))
