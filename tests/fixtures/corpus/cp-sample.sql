-- Workstream 1 fixture: Criminal Code sample from the 2009 republication.
-- Source: Monitorul Oficial nr. 72-74 of 14 April 2009, art. 195 (issue id 1510), PDF sha256 166117b2c60b45bdc06b123432e58f52f19bd5a766a1186748b5e08a423b692a
-- Articles 16, 60, 95, 97 and 326 with every alineat and litera, as printed in 2009.
-- See tests/fixtures/README.md for how it was made and what it leaves out.
begin;

insert into source_document (sha256, source, url, retrieved_at, media_type, path) values
  ('166117b2c60b45bdc06b123432e58f52f19bd5a766a1186748b5e08a423b692a', 'monitorul', 'https://monitorul.gov.md/flow/services/view.php?doc=EuXcH0wla6fKjR6hyYy0.pdf&format=pdf&subfolder=December2021/', '2026-12-19T17:54:52Z', 'application/pdf', '16/166117b2c60b45bdc06b123432e58f52f19bd5a766a1186748b5e08a423b692a.pdf')
  on conflict (sha256) do nothing;  -- the same PDF may already be in the raw store (gazette sync)

insert into act (id, kind, number, adopted_on, published_on, in_force_on, gazette_ref, title, source_sha256) values
  ('cp', 'code', '985-XV', '2002-04-18', '2009-04-14', null, 'MO72-74/14.04.2009 art.195', 'Codul penal al Republicii Moldova', '166117b2c60b45bdc06b123432e58f52f19bd5a766a1186748b5e08a423b692a');

insert into provision (id, act_id, parent_id, ordinal, heading) values
  ('md/cp/art-16', 'cp', null, 16, 'Clasificarea infracțiunilor'),
  ('md/cp/art-16/alin-1', 'cp', 'md/cp/art-16', 1, null),
  ('md/cp/art-16/alin-2', 'cp', 'md/cp/art-16', 2, null),
  ('md/cp/art-16/alin-3', 'cp', 'md/cp/art-16', 3, null),
  ('md/cp/art-16/alin-4', 'cp', 'md/cp/art-16', 4, null),
  ('md/cp/art-16/alin-5', 'cp', 'md/cp/art-16', 5, null),
  ('md/cp/art-16/alin-6', 'cp', 'md/cp/art-16', 6, null),
  ('md/cp/art-60', 'cp', null, 60, 'Prescripția tragerii la răspundere penală'),
  ('md/cp/art-60/alin-1', 'cp', 'md/cp/art-60', 1, null),
  ('md/cp/art-60/alin-1/lit-a', 'cp', 'md/cp/art-60/alin-1', 1, null),
  ('md/cp/art-60/alin-1/lit-b', 'cp', 'md/cp/art-60/alin-1', 2, null),
  ('md/cp/art-60/alin-1/lit-c', 'cp', 'md/cp/art-60/alin-1', 3, null),
  ('md/cp/art-60/alin-1/lit-d', 'cp', 'md/cp/art-60/alin-1', 4, null),
  ('md/cp/art-60/alin-1/lit-e', 'cp', 'md/cp/art-60/alin-1', 5, null),
  ('md/cp/art-60/alin-2', 'cp', 'md/cp/art-60', 2, null),
  ('md/cp/art-60/alin-3', 'cp', 'md/cp/art-60', 3, null),
  ('md/cp/art-60/alin-4', 'cp', 'md/cp/art-60', 4, null),
  ('md/cp/art-60/alin-5', 'cp', 'md/cp/art-60', 5, null),
  ('md/cp/art-60/alin-6', 'cp', 'md/cp/art-60', 6, null),
  ('md/cp/art-60/alin-7', 'cp', 'md/cp/art-60', 7, null),
  ('md/cp/art-60/alin-8', 'cp', 'md/cp/art-60', 8, null),
  ('md/cp/art-95', 'cp', null, 95, 'Liberarea de la executarea pedepsei a persoanelor grav bolnave'),
  ('md/cp/art-95/alin-1', 'cp', 'md/cp/art-95', 1, null),
  ('md/cp/art-95/alin-2', 'cp', 'md/cp/art-95', 2, null),
  ('md/cp/art-95/alin-4', 'cp', 'md/cp/art-95', 3, null),
  ('md/cp/art-97', 'cp', null, 97, 'Prescripția executării sentinței de condamnare'),
  ('md/cp/art-97/alin-1', 'cp', 'md/cp/art-97', 1, null),
  ('md/cp/art-97/alin-1/lit-a', 'cp', 'md/cp/art-97/alin-1', 1, null),
  ('md/cp/art-97/alin-1/lit-b', 'cp', 'md/cp/art-97/alin-1', 2, null),
  ('md/cp/art-97/alin-1/lit-c', 'cp', 'md/cp/art-97/alin-1', 3, null),
  ('md/cp/art-97/alin-1/lit-d', 'cp', 'md/cp/art-97/alin-1', 4, null),
  ('md/cp/art-97/alin-1/lit-e', 'cp', 'md/cp/art-97/alin-1', 5, null),
  ('md/cp/art-97/alin-2', 'cp', 'md/cp/art-97', 2, null),
  ('md/cp/art-97/alin-3', 'cp', 'md/cp/art-97', 3, null),
  ('md/cp/art-97/alin-4', 'cp', 'md/cp/art-97', 4, null),
  ('md/cp/art-326', 'cp', null, 326, 'Traficul de influență'),
  ('md/cp/art-326/alin-1', 'cp', 'md/cp/art-326', 1, null),
  ('md/cp/art-326/alin-2', 'cp', 'md/cp/art-326', 2, null),
  ('md/cp/art-326/alin-2/lit-b', 'cp', 'md/cp/art-326/alin-2', 1, null),
  ('md/cp/art-326/alin-2/lit-c', 'cp', 'md/cp/art-326/alin-2', 2, null),
  ('md/cp/art-326/alin-3', 'cp', 'md/cp/art-326', 3, null),
  ('md/cp/art-326/alin-3/lit-a', 'cp', 'md/cp/art-326/alin-3', 1, null),
  ('md/cp/art-326/alin-3/lit-b', 'cp', 'md/cp/art-326/alin-3', 2, null);

insert into provision_version (provision_id, valid_from, valid_to, text, amended_by, content_hash) values
  ('md/cp/art-16', '2009-04-14', null, 'Articolul 16. Clasificarea infracțiunilor
(1) În funcție de caracterul și gradul prejudiciabil, infracțiunile prevăzute de prezentul cod sînt clasificate în următoarele categorii: ușoare, mai puțin grave, grave, deosebit de grave și excepțional de grave.
(2) Infracțiuni ușoare se consideră faptele pentru care legea penală prevede în calitate de pedeapsă maximă pedeapsa închisorii pe un termen de pînă la 2 ani inclusiv.
(3) Infracțiuni mai puțin grave se consideră faptele pentru care legea penală prevede pedeapsa maximă cu închisoare pe un termen de pînă la 5 ani inclusiv.
(4) Infracțiuni grave se consideră faptele pentru care legea penală prevede pedeapsa maximă cu închisoare pe un termen de pînă la 12 ani inclusiv.
(5) Infracțiuni deosebit de grave se consideră infracțiunile săvîrșite cu intenție pentru care legea penală prevede pedeapsa maximă cu închisoare pe un termen ce depășește 12 ani.
(6) Infracțiuni excepțional de grave se consideră infracțiunile săvîrșite cu intenție pentru care legea penală prevede detențiune pe viață.', null, '33561779d7cd2f4a94c2ecea5ae0263d7fe7516e36544f1da12252a0f06359e5'),
  ('md/cp/art-16/alin-1', '2009-04-14', null, '(1) În funcție de caracterul și gradul prejudiciabil, infracțiunile prevăzute de prezentul cod sînt clasificate în următoarele categorii: ușoare, mai puțin grave, grave, deosebit de grave și excepțional de grave.', null, 'e683603c5ff3442858dc8ca7c4e9750ea5a02ae52d5e9505baaa771576826cb1'),
  ('md/cp/art-16/alin-2', '2009-04-14', null, '(2) Infracțiuni ușoare se consideră faptele pentru care legea penală prevede în calitate de pedeapsă maximă pedeapsa închisorii pe un termen de pînă la 2 ani inclusiv.', null, '0ff2b6ebca75e173b24ba0babbf79e0e01e00287dc7b5ef5a26412dbe43ea04e'),
  ('md/cp/art-16/alin-3', '2009-04-14', null, '(3) Infracțiuni mai puțin grave se consideră faptele pentru care legea penală prevede pedeapsa maximă cu închisoare pe un termen de pînă la 5 ani inclusiv.', null, '42320441610eba129e83932c750b5330945404a439a80af60ee4714024de89d0'),
  ('md/cp/art-16/alin-4', '2009-04-14', null, '(4) Infracțiuni grave se consideră faptele pentru care legea penală prevede pedeapsa maximă cu închisoare pe un termen de pînă la 12 ani inclusiv.', null, 'dbeb8b62616037db90b58881f928fca3e323f15fe31d5ff31da194cf689aa4a7'),
  ('md/cp/art-16/alin-5', '2009-04-14', null, '(5) Infracțiuni deosebit de grave se consideră infracțiunile săvîrșite cu intenție pentru care legea penală prevede pedeapsa maximă cu închisoare pe un termen ce depășește 12 ani.', null, '37755c5a97d77b3a8e3e1d84db2c8e10f606e9d45ad6d6256c016c5f154a8fe4'),
  ('md/cp/art-16/alin-6', '2009-04-14', null, '(6) Infracțiuni excepțional de grave se consideră infracțiunile săvîrșite cu intenție pentru care legea penală prevede detențiune pe viață.', null, '410723e8a3b301896693fb348a9860799ae3e187249ac05b2a42b2405f4c7090'),
  ('md/cp/art-60', '2009-04-14', null, 'Articolul 60. Prescripția tragerii la răspundere penală
(1) Persoana se liberează de răspundere penală dacă din ziua săvîrșirii infracțiunii au expirat următoarele termene:
a) 2 ani de la săvîrșirea unei infracțiuni ușoare;
b) 5 ani de la săvîrșirea unei infracțiuni mai puțin grave;
c) 15 ani de la săvîrșirea unei infracțiuni grave;
d) 20 de ani de la săvîrșirea unei infracțiuni deosebit de grave;
e) 25 de ani de la săvîrșirea unei infracțiuni excepțional de grave.
(2) Prescripția curge din ziua săvîrșirii infracțiunii și pînă la data rămînerii definitive a hotărîrii instanței de judecată.
(3) În cazul săvîrșirii de către persoană a unei noi infracțiuni, prescripția se calculează pentru fiecare infracțiune separat.
(4) Prescripția se va întrerupe dacă, pînă la expirarea termenelor prevăzute la alin.(1), persoana va săvîrși o infracțiune pentru care, conform prezentului cod, poate fi aplicată pedeapsa cu închisoare pe un termen mai mare de 2 ani. Calcularea prescripției în acest caz începe din momentul săvîrșirii unei infracțiuni noi.
(5) Curgerea prescripției se suspendă dacă persoana care a săvîrșit infracțiunea se sustrage de la urmărirea penală sau de la judecată. În aceste cazuri, curgerea prescripției se reia din momentul reținerii persoanei sau din momentul autodenunțării. Însă persoana nu poate fi trasă la răspundere penală dacă de la data săvîrșirii infracțiunii au trecut 25 de ani și prescripția nu a fost întreruptă prin săvîrșirea unei noi infracțiuni.
(6) Aplicarea prescripției față de persoana care a săvîrșit o infracțiune excepțional de gravă se decide de către instanța de judecată. Dacă instanța nu va găsi posibilă aplicarea prescripției și liberarea de răspundere penală, detențiunea pe viață se va înlocui cu închisoare pe 30 de ani.
(7) Termenele prescripției de tragere la răspundere penală se reduc pe jumătate pentru persoanele care la data săvîrșirii infracțiunii erau minori.
(8) Prescripția nu se aplică persoanelor care au săvîrșit infracțiuni contra păcii și securității omenirii, infracțiuni de război sau alte infracțiuni prevăzute de tratatele internaționale la care Republica Moldova este parte.', null, '5eb43e4ab80cab6b69dd7edb7363d8000da4786cf35bb76353ec3843a89ed10f'),
  ('md/cp/art-60/alin-1', '2009-04-14', null, '(1) Persoana se liberează de răspundere penală dacă din ziua săvîrșirii infracțiunii au expirat următoarele termene:
a) 2 ani de la săvîrșirea unei infracțiuni ușoare;
b) 5 ani de la săvîrșirea unei infracțiuni mai puțin grave;
c) 15 ani de la săvîrșirea unei infracțiuni grave;
d) 20 de ani de la săvîrșirea unei infracțiuni deosebit de grave;
e) 25 de ani de la săvîrșirea unei infracțiuni excepțional de grave.', null, '8a285664b8f308f06f29940d9059f81c4c4e7f033425eef92288148971e44ae0'),
  ('md/cp/art-60/alin-1/lit-a', '2009-04-14', null, 'a) 2 ani de la săvîrșirea unei infracțiuni ușoare;', null, '8c5d77b2656b2be0349d292cbc153f27f2faa96b8799e3a4ee69087074c81ce0'),
  ('md/cp/art-60/alin-1/lit-b', '2009-04-14', null, 'b) 5 ani de la săvîrșirea unei infracțiuni mai puțin grave;', null, '057d3d5ecdef1093799fcbcc63c0efdd0ca307970f60897e0fa5153430d5d561'),
  ('md/cp/art-60/alin-1/lit-c', '2009-04-14', null, 'c) 15 ani de la săvîrșirea unei infracțiuni grave;', null, 'a0e4a782cfa0def9788f08a329acc9bb5339f025d7f6c870210fdbf75fbb6bea'),
  ('md/cp/art-60/alin-1/lit-d', '2009-04-14', null, 'd) 20 de ani de la săvîrșirea unei infracțiuni deosebit de grave;', null, '271e656a091114b38052bfa2fa206eb024a043efc9a9ed2c17b37923b7691e71'),
  ('md/cp/art-60/alin-1/lit-e', '2009-04-14', null, 'e) 25 de ani de la săvîrșirea unei infracțiuni excepțional de grave.', null, '25bf7715540265797f0bbf0d5ff67c12ac7b922a13c2e084cff36c5f95bccff2'),
  ('md/cp/art-60/alin-2', '2009-04-14', null, '(2) Prescripția curge din ziua săvîrșirii infracțiunii și pînă la data rămînerii definitive a hotărîrii instanței de judecată.', null, 'c28b049ea4f1210e681e7e91cb8f2eb945f2e678db3285b33fbb7d4a212e9429'),
  ('md/cp/art-60/alin-3', '2009-04-14', null, '(3) În cazul săvîrșirii de către persoană a unei noi infracțiuni, prescripția se calculează pentru fiecare infracțiune separat.', null, '118c47576545a6bd3b75b2760883e54daa8f45715e91e7865159168ab8646b38'),
  ('md/cp/art-60/alin-4', '2009-04-14', null, '(4) Prescripția se va întrerupe dacă, pînă la expirarea termenelor prevăzute la alin.(1), persoana va săvîrși o infracțiune pentru care, conform prezentului cod, poate fi aplicată pedeapsa cu închisoare pe un termen mai mare de 2 ani. Calcularea prescripției în acest caz începe din momentul săvîrșirii unei infracțiuni noi.', null, '0a5565b8147794a4ae3d7f65e022808fb26ffa5ce15e1a49eae5eea1d5e7c129'),
  ('md/cp/art-60/alin-5', '2009-04-14', null, '(5) Curgerea prescripției se suspendă dacă persoana care a săvîrșit infracțiunea se sustrage de la urmărirea penală sau de la judecată. În aceste cazuri, curgerea prescripției se reia din momentul reținerii persoanei sau din momentul autodenunțării. Însă persoana nu poate fi trasă la răspundere penală dacă de la data săvîrșirii infracțiunii au trecut 25 de ani și prescripția nu a fost întreruptă prin săvîrșirea unei noi infracțiuni.', null, 'e550db2f9a2051d7c68bc86cbccd63703226caff33262272ce1dad2842778980'),
  ('md/cp/art-60/alin-6', '2009-04-14', null, '(6) Aplicarea prescripției față de persoana care a săvîrșit o infracțiune excepțional de gravă se decide de către instanța de judecată. Dacă instanța nu va găsi posibilă aplicarea prescripției și liberarea de răspundere penală, detențiunea pe viață se va înlocui cu închisoare pe 30 de ani.', null, '4aabc84e57337b605b5aab1f8c9bc31a7827d1c853d96adecd9fba4c31054d9c'),
  ('md/cp/art-60/alin-7', '2009-04-14', null, '(7) Termenele prescripției de tragere la răspundere penală se reduc pe jumătate pentru persoanele care la data săvîrșirii infracțiunii erau minori.', null, 'b5f367a4a9e5da2dfbf7236f48a7d1e9c8d01024a87bccd2a89ecbf01e479c55'),
  ('md/cp/art-60/alin-8', '2009-04-14', null, '(8) Prescripția nu se aplică persoanelor care au săvîrșit infracțiuni contra păcii și securității omenirii, infracțiuni de război sau alte infracțiuni prevăzute de tratatele internaționale la care Republica Moldova este parte.', null, 'fe31bc75120bccb08528939137655e82da60b63f583306c586b698805a45a405'),
  ('md/cp/art-95', '2009-04-14', null, 'Articolul 95. Liberarea de la executarea pedepsei a persoanelor grav bolnave
(1) Persoana care, în timpul executării pedepsei, s-a îmbolnăvit de o boală psihică, ce o lipsește de posibilitatea de a-și da seama de acțiunile sale sau de a le dirija, este liberată de executarea pedepsei. Acestei persoane instanța de judecată îi poate aplica măsuri de constrîngere cu caracter medical.
(2) Persoana care, după săvîrșirea infracțiunii sau în timpul executării pedepsei, s-a îmbolnăvit de o boală gravă, alta decît cea specificată la alin.(1), ce împiedică executarea pedepsei, poate fi liberată de executarea pedepsei de către instanța de judecată.
(4) Persoanele menționate la alin.(1) și (2), în cazul însănătoșirii lor, pot fi supuse pedepsei dacă nu au expirat termenele prescripției prevăzute la art.60 și 97.', null, '3293c24e3407bbe0c41f0dfe4dd2578ad7e4f6cb9ed8990c13a18a088c3c80da'),
  ('md/cp/art-95/alin-1', '2009-04-14', null, '(1) Persoana care, în timpul executării pedepsei, s-a îmbolnăvit de o boală psihică, ce o lipsește de posibilitatea de a-și da seama de acțiunile sale sau de a le dirija, este liberată de executarea pedepsei. Acestei persoane instanța de judecată îi poate aplica măsuri de constrîngere cu caracter medical.', null, 'b8a7691b79fd8b3629d13887fc4bb20468d5d070bc1e7aa74768d669264ae2f0'),
  ('md/cp/art-95/alin-2', '2009-04-14', null, '(2) Persoana care, după săvîrșirea infracțiunii sau în timpul executării pedepsei, s-a îmbolnăvit de o boală gravă, alta decît cea specificată la alin.(1), ce împiedică executarea pedepsei, poate fi liberată de executarea pedepsei de către instanța de judecată.', null, '622497a410b5882668209e166f6211270a14cb778d7a1fa592ff04779da4dcea'),
  ('md/cp/art-95/alin-4', '2009-04-14', null, '(4) Persoanele menționate la alin.(1) și (2), în cazul însănătoșirii lor, pot fi supuse pedepsei dacă nu au expirat termenele prescripției prevăzute la art.60 și 97.', null, '17b286eeed95235720e8633f14bf0a06aeb2b9c8743e96c9bedfb15c6cecae46'),
  ('md/cp/art-97', '2009-04-14', null, 'Articolul 97. Prescripția executării sentinței de condamnare
(1) Sentința de condamnare nu se pune în executare dacă acest lucru nu a fost făcut în următoarele termene, calculate din ziua în care aceasta a rămas definitivă:
a) 2 ani, în caz de condamnare pentru o infracțiune ușoară;
b) 6 ani, în caz de condamnare pentru o infracțiune mai puțin gravă;
c) 10 ani, în caz de condamnare pentru o infracțiune gravă;
d) 15 ani, în caz de condamnare pentru o infracțiune deosebit de gravă;
e) 20 de ani, în caz de condamnare pentru o infracțiune excepțional de gravă.
(2) Termenele de prescripție a executării pedepsei se reduc pe jumătate pentru persoanele care, la data săvîrșirii infracțiunii, erau minori.
(3) Curgerea prescripției se întrerupe dacă persoana se sustrage de la executarea pedepsei sau dacă, pînă la expirarea termenelor prevăzute la alin.(1) și (2), săvîrșește cu intenție o nouă infracțiune. În cazul eschivării de la executarea pedepsei, curgerea termenului de prescripție începe din momentul prezentării persoanei pentru executarea pedepsei sau din momentul reținerii acesteia, iar în caz de comitere a unei noi infracțiuni – din momentul săvîrșirii ei.
(4) Prescripția nu înlătură executarea pedepselor principale stabilite pentru infracțiunile contra păcii și securității omenirii sau pentru infracțiunile de război, prevăzute la art.135-137, 139 și 143.', null, '54b1106f631afdc63a58d8d43a26520db158777d2c2f390869429f4962da3b31'),
  ('md/cp/art-97/alin-1', '2009-04-14', null, '(1) Sentința de condamnare nu se pune în executare dacă acest lucru nu a fost făcut în următoarele termene, calculate din ziua în care aceasta a rămas definitivă:
a) 2 ani, în caz de condamnare pentru o infracțiune ușoară;
b) 6 ani, în caz de condamnare pentru o infracțiune mai puțin gravă;
c) 10 ani, în caz de condamnare pentru o infracțiune gravă;
d) 15 ani, în caz de condamnare pentru o infracțiune deosebit de gravă;
e) 20 de ani, în caz de condamnare pentru o infracțiune excepțional de gravă.', null, 'd732940a184ee7210dd44378bd95b2336164806bac302ab890e3d5672d858b87'),
  ('md/cp/art-97/alin-1/lit-a', '2009-04-14', null, 'a) 2 ani, în caz de condamnare pentru o infracțiune ușoară;', null, 'e9bc6ab75c96977f817fdc780a00c1716133831e16f20e9925ab90d2f11a7603'),
  ('md/cp/art-97/alin-1/lit-b', '2009-04-14', null, 'b) 6 ani, în caz de condamnare pentru o infracțiune mai puțin gravă;', null, 'ddcb35ca922c302cac3f7c2bbc21cc0f25994ba71848a08d17e0792739e47306'),
  ('md/cp/art-97/alin-1/lit-c', '2009-04-14', null, 'c) 10 ani, în caz de condamnare pentru o infracțiune gravă;', null, 'fefcc557211541ecc1bacfcbe581e7e4bba6e563272734efe3ec534b43fa85ab'),
  ('md/cp/art-97/alin-1/lit-d', '2009-04-14', null, 'd) 15 ani, în caz de condamnare pentru o infracțiune deosebit de gravă;', null, 'f6b794f5a219e8a07531ac7dd1af1b3dbb3ae6845c5e70332dd266cf0bc2859a'),
  ('md/cp/art-97/alin-1/lit-e', '2009-04-14', null, 'e) 20 de ani, în caz de condamnare pentru o infracțiune excepțional de gravă.', null, '6d552f69c77be6f69d2d1fff62e375288fbd930a7a9c238652e4ce7e01f10e24'),
  ('md/cp/art-97/alin-2', '2009-04-14', null, '(2) Termenele de prescripție a executării pedepsei se reduc pe jumătate pentru persoanele care, la data săvîrșirii infracțiunii, erau minori.', null, '412581efb32299b80ce8ad754a349f9f71c9179a9b0a162ffb383b528e5e335c'),
  ('md/cp/art-97/alin-3', '2009-04-14', null, '(3) Curgerea prescripției se întrerupe dacă persoana se sustrage de la executarea pedepsei sau dacă, pînă la expirarea termenelor prevăzute la alin.(1) și (2), săvîrșește cu intenție o nouă infracțiune. În cazul eschivării de la executarea pedepsei, curgerea termenului de prescripție începe din momentul prezentării persoanei pentru executarea pedepsei sau din momentul reținerii acesteia, iar în caz de comitere a unei noi infracțiuni – din momentul săvîrșirii ei.', null, '23283e2260b02420824cb3f933c67accf7103e60d7ac0105319bdc6caec3a124'),
  ('md/cp/art-97/alin-4', '2009-04-14', null, '(4) Prescripția nu înlătură executarea pedepselor principale stabilite pentru infracțiunile contra păcii și securității omenirii sau pentru infracțiunile de război, prevăzute la art.135-137, 139 și 143.', null, 'd0efdbf11fab36d8c37399476b35331261dd67a4dcf0db754c6a63641d3e3652'),
  ('md/cp/art-326', '2009-04-14', null, 'Articolul 326. Traficul de influență
(1) Primirea sau extorcarea de bani, titluri de valoare, alte bunuri sau avantaje patrimoniale, acceptarea de servicii, bunuri sau avantaje, personal sau prin mijlocitor, pentru sine sau pentru o altă persoană, săvîrșite intenționat de către o persoană care are influență sau care susține că are influență asupra unui funcționar, în scopul de a-l face să îndeplinească ori să nu îndeplinească acțiuni ce intră în obligațiile lui de serviciu, indiferent dacă asemenea acțiuni au fost sau nu săvîrșite,
se pedepsesc cu amendă în mărime de la 500 la 1.500 unități convenționale sau cu închisoare de pînă la 3 ani.
(2) Aceleași acțiuni urmate de influența promisă sau de obținerea rezultatului urmărit, săvîrșite:
b) de două sau mai multe persoane;
c) cu primirea de bunuri sau avantaje în proporții mari,
se pedepsesc cu amendă în mărime de la 1.000 la 3.000 unități convenționale sau cu închisoare de la 2 la 6 ani.
(3) Acțiunile prevăzute la alin.(1) sau (2), săvîrșite:
a) cu primirea de bunuri sau avantaje în proporții deosebit de mari;
b) în interesul unui grup criminal organizat sau al unei organizații criminale,
se pedepsesc cu închisoare de la 3 la 7 ani cu amendă în mărime de la 500 la 1.500 unități convenționale.', null, '59f46cafc2965361784ac6aa545b4b5602a09fbab93e9e8de06c63a564a53ac8'),
  ('md/cp/art-326/alin-1', '2009-04-14', null, '(1) Primirea sau extorcarea de bani, titluri de valoare, alte bunuri sau avantaje patrimoniale, acceptarea de servicii, bunuri sau avantaje, personal sau prin mijlocitor, pentru sine sau pentru o altă persoană, săvîrșite intenționat de către o persoană care are influență sau care susține că are influență asupra unui funcționar, în scopul de a-l face să îndeplinească ori să nu îndeplinească acțiuni ce intră în obligațiile lui de serviciu, indiferent dacă asemenea acțiuni au fost sau nu săvîrșite,
se pedepsesc cu amendă în mărime de la 500 la 1.500 unități convenționale sau cu închisoare de pînă la 3 ani.', null, '9e7c028b947f59f360f58c8c03967fb5d0e53aad5a21c673575b38fff5f4f6e3'),
  ('md/cp/art-326/alin-2', '2009-04-14', null, '(2) Aceleași acțiuni urmate de influența promisă sau de obținerea rezultatului urmărit, săvîrșite:
b) de două sau mai multe persoane;
c) cu primirea de bunuri sau avantaje în proporții mari,
se pedepsesc cu amendă în mărime de la 1.000 la 3.000 unități convenționale sau cu închisoare de la 2 la 6 ani.', null, '836c3b5f22119dd1dd8d46b9f1f08304ebaa463ce323dd3b18f2322046fd8859'),
  ('md/cp/art-326/alin-2/lit-b', '2009-04-14', null, 'b) de două sau mai multe persoane;', null, '0277b7c117f2addef319559e9d6daab5a95800178f9a0cf5d93b34c9a85d3cb1'),
  ('md/cp/art-326/alin-2/lit-c', '2009-04-14', null, 'c) cu primirea de bunuri sau avantaje în proporții mari,', null, '19bef624bbfafbb462acaa80d8dba3087af0d26013cc997e063d47d31ea44f95'),
  ('md/cp/art-326/alin-3', '2009-04-14', null, '(3) Acțiunile prevăzute la alin.(1) sau (2), săvîrșite:
a) cu primirea de bunuri sau avantaje în proporții deosebit de mari;
b) în interesul unui grup criminal organizat sau al unei organizații criminale,
se pedepsesc cu închisoare de la 3 la 7 ani cu amendă în mărime de la 500 la 1.500 unități convenționale.', null, '4647ab5e9eb0b8fa666ee437f9bccdb9440ce579c59dbdd505951a2fc041f7d5'),
  ('md/cp/art-326/alin-3/lit-a', '2009-04-14', null, 'a) cu primirea de bunuri sau avantaje în proporții deosebit de mari;', null, 'be16d3ba77aa1a6f5e2ecb7eecc1d853801fa9a490693d1140cc96480ee9ebb1'),
  ('md/cp/art-326/alin-3/lit-b', '2009-04-14', null, 'b) în interesul unui grup criminal organizat sau al unei organizații criminale,', null, '2654e3c9a3008f482f461bf29daab8654ac94a52750f6ff3985c37efdd214a2d');

insert into reference (from_provision, from_valid_from, to_provision, citation) values
  ('md/cp/art-60/alin-4', '2009-04-14', 'md/cp/art-60/alin-1', 'alin.(1)'),
  ('md/cp/art-95/alin-2', '2009-04-14', 'md/cp/art-95/alin-1', 'alin.(1)'),
  ('md/cp/art-95/alin-4', '2009-04-14', 'md/cp/art-95/alin-1', 'alin.(1) și (2)'),
  ('md/cp/art-95/alin-4', '2009-04-14', 'md/cp/art-95/alin-2', 'alin.(1) și (2)'),
  ('md/cp/art-95/alin-4', '2009-04-14', 'md/cp/art-60', 'art.60 și 97'),
  ('md/cp/art-95/alin-4', '2009-04-14', 'md/cp/art-97', 'art.60 și 97'),
  ('md/cp/art-97/alin-3', '2009-04-14', 'md/cp/art-97/alin-1', 'alin.(1) și (2)'),
  ('md/cp/art-97/alin-3', '2009-04-14', 'md/cp/art-97/alin-2', 'alin.(1) și (2)'),
  ('md/cp/art-326/alin-3', '2009-04-14', 'md/cp/art-326/alin-1', 'alin.(1) sau (2)'),
  ('md/cp/art-326/alin-3', '2009-04-14', 'md/cp/art-326/alin-2', 'alin.(1) sau (2)');

commit;
