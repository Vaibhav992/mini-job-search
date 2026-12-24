# Learning: Daily Job Matcher

Ye file project ko phase by phase samjhati hai. Har phase ke baad uska section yahan add hoga: kya bana, kyun bana, flow kya hai, aur khud kaise check karna hai.

## Project ek line mein

Har subah nayi jobs laao, mere resume se match karke rank karo, aur top 5 ke liye tailored CV banao.

```
careers pages + job boards
          |
          v
   jobs (Neon Postgres) ---> embedding (pgvector)
          |                        |
          |        resume ---------+
          v                        v
     filter  --->  rank  --->  top 5  --->  LLM se tailored CV
                                              |
                    FastAPI  <----------------+
                       |
                   Streamlit UI
```

## Meri requirements

| Kya chahiye | Kis phase mein |
|---|---|
| Real job platforms se jobs (Ashby, Greenhouse, Lever, SmartRecruiters aur baaki) | 2 |
| Apna company dataset | 2 |
| Form: resume upload, meri requirements, minimum match score | 3 (logic), 6 (screen) |
| Resume ke against rank, 0 se 100 match score | 3 |
| Top 5 jobs ke liye tailored CV | 4 |
| Schedule main khud set karun: time, din, on/off | 5 (logic), 6 (screen) |
| Sab kuch local Docker mein chale | 7 |
| Kya kyun chuna, uski approach file | 7 |

## Phases

| Phase | Kya banega | Status |
|---|---|---|
| 1 | Foundation: config, Neon schema, database layer | Done |
| 2 | Company dataset aur job platforms | Done |
| 3 | Resume, requirements aur match score | Done |
| 4 | Top 5 ke liye tailored CV, fact check ke saath | Code done, asli LLM key par run baaki |
| 5 | FastAPI aur apna schedule | Done |
| 6 | Streamlit UI | Done |
| 7 | Docker, poora run, README aur APPROACH.md | Done |
| Deploy | Streamlit Community Cloud | Code taiyaar, GitHub push aur keys baaki |

Rule: ek baar mein ek phase. Phase check hone ke baad hi agla shuru hoga.

### Phase 3 mein: resume, requirements, match score

- Resume PDF ya DOCX se text nikalna, usse skills aur experience.
- Requirements: kaunse role, zaroori skills, kitna experience, location, remote chahiye ya nahi, kaunsi companies ya words nahi chahiye.
- Match score 0 se 100. Sirf ek number nahi, uske parts bhi dikhenge: skills kitni mili, role kitna mila, experience aur location theek hai ya nahi.
- Minimum match score main set karunga. Usse neeche ki job top 5 mein nahi aayegi, chahe us din 5 se kam jobs bachein.

### Phase 4 mein: tailored CV

- Top 5 jobs ke liye DeepSeek ya OpenRouter se CV, DOCX download ke saath.
- LLM ko naya experience ya skill jodne ki ijazat nahi. Jo resume mein nahi hai, use code pakad kar hata dega.

### Phase 5 mein: API aur schedule

- Time, din aur on/off database mein save honge, `.env` mein nahi. UI se badla to restart ke bina lag jayega.
- "Abhi chalao" button wala route bhi.
- Laptop subah band tha to app start hote hi us din ka chhoota hua run chal jayega.

### Phase 6 mein: UI

- **My profile:** resume upload, requirements form, minimum match score.
- **Today's matches:** top 5, score ke parts, source ka naam, asli job link, CV download. RemoteOK ki terms mein source ka naam aur link dikhana zaroori hai.
- **Companies:** dataset dekho, nayi company careers URL se jodo.
- **Schedule:** time aur din set karo, purane runs dekho.

### Phase 7 mein: Docker

- `docker compose up` se API aur UI dono start. Database Neon par hi rahega.
- Schedule tabhi chalega jab PC on ho aur Docker Desktop chal raha ho.

---

## Phase 1: Foundation

### Files

| File | Kaam |
|---|---|
| `requirements.txt` | Packages, fixed versions ke saath |
| `.env.example` | Kaunsi keys chahiye, uska template |
| `app/config.py` | `.env` padhkar ek `settings` object deta hai |
| `app/schema.sql` | Saari tables |
| `app/db.py` | Database connection aur query helpers |

### Flow

```
.env --> config.py (settings) --> db.open_pool()
                                     |
                                     |-- pgvector extension on
                                     |-- schema.sql chalao
                                     |-- connection pool kholo
                                     v
                            db.rows / db.row / db.execute
```

`schema.sql` mein har jagah `if not exists` hai, isliye app jitni baar bhi start ho, purana data safe rehta hai.

### config.py

- `BaseSettings` (pydantic) `.env` ki `DATABASE_URL` ko apne aap `settings.database_url` bana deta hai. Galat value ho to app start par hi error aata hai.
- `Literal["deepseek", "openrouter"]` ka matlab hai provider sirf ye do ho sakte hain.
- DeepSeek aur OpenRouter dono ka chat API ek jaisa hai. Isliye code ek hi hai, sirf base URL, model aur key badalte hain.

### Tables

| Table | Kya rakhti hai |
|---|---|
| `companies` | Mera company dataset: naam, careers page, kitni jobs, top skills |
| `discovery_attempts` | Kis company ka job board dhoondha ja chuka hai, taaki roz dobara na dhoondhe |
| `jobs` | Har opening, uski skills aur embedding |
| `resumes` | Upload kiya hua resume aur usse nikla profile |
| `settings` | Meri requirements, aur Phase 5 mein schedule |
| `runs` | Har subah ke run ka status aur error |
| `matches` | Resume aur job ka score, rank, aur tailored CV |

### Kyun aise banaya

**Neon Postgres + pgvector, alag vector DB nahi.** Jobs aur unke vectors ek hi row mein hain. "Remote ho, is hafte ki ho, aur resume se milti ho" ek hi SQL query mein ho jata hai. Pinecone jaisa alag DB lete to do jagah ka data sync karna padta.

**`vector(384)`.** Embedding model `bge-small-en-v1.5` hai, jo 384 numbers deta hai. Ye laptop par hi chalta hai, isliye hazaaron jobs embed karne ka API kharcha zero hai. DeepSeek ke docs mein embeddings API ka zikr nahi mila.

**`<=>` operator.** Ye do vectors ki cosine distance hai. `1 - distance` similarity hai: 1 matlab bilkul same direction, 0 matlab koi relation nahi.

**`unique (source, external_id)`.** Wahi job kal phir aaye to nayi row nahi banegi, purani update hogi.

**`unique (resume_id, job_id)` in matches.** Ek job ek resume ke liye ek hi baar match hogi, isliye roz wahi top 5 repeat nahi honge.

**`where active` aur `where status = 'running'` wale unique index.** Inhe partial unique index kehte hain. Database khud guarantee deta hai ki ek time par ek hi active resume aur ek hi run chale. Subah ka schedule aur manual button saath mein dab jaye, tab bhi do run nahi chalenge.

**`min_size=0` aur `max_idle=60` in pool.** Kaam na ho to connections band ho jate hain, taaki Neon ka compute so sake.

**Vector index (HNSW) abhi nahi.** Itni jobs par seedha search kaafi hai aur result exact aata hai. Data bahut bada ho tab index jodenge.

### Khud check karo

1. `.env.example` ko copy karke `.env` banao aur `DATABASE_URL` mein Neon ka pooled connection string daalo.
2. Project folder mein ye chalao:

```powershell
.\.venv\Scripts\python -c "from app import db; db.open_pool(); print(db.row('select count(*) as tables from information_schema.tables where table_schema = current_schema()')); db.close_pool()"
```

Naye Neon database par `{'tables': 7}` aana chahiye.

### Kya check hua

Local Postgres 16 + pgvector 0.6.2 par: schema do baar chala, vector search ne sahi order diya, doosra active resume aur doosra running run dono database ne roke. Neon par abhi nahi chala, kyunki uski key `.env` mein aani baaki hai.

---

## Phase 2: Company dataset aur job platforms

### Files

| File | Kaam |
|---|---|
| `data/candidates.txt` | Company naam jinhe check karna hai. Yahan naam jodna mera kaam hai |
| `data/companies.csv` | Verified dataset: naam, platform, board ID, careers URL |
| `scripts/build_companies.py` | candidates se companies.csv banata hai |
| `app/sources.py` | Har platform ka reader. Sab ek hi format `JobPost` dete hain |
| `app/companies.py` | Company ka board dhoondhna, verify karna, stats nikalna |
| `app/ingest.py` | Poora pull: sab boards padho, database mein save karo |
| `app/skills.py`, `data/skills.txt` | Job text se skills nikalna |
| `app/text.py` | HTML saaf karna, dates padhna, hash banana |

### Kahan se jobs aati hain

**Company careers boards (6 platforms):** Ashby, Greenhouse, Lever, SmartRecruiters, Workable, Recruitee. Zyadatar tech companies ka careers page peeche se inhi mein se kisi par chalta hai, aur ye sab public JSON dete hain. Login ya key nahi lagti.

**Public job boards (6 feeds):** Remotive, RemoteOK, Arbeitnow, Jobicy, Himalayas, We Work Remotely.

**LinkedIn, Naukri, Indeed kyun nahi:** inka koi public jobs API nahi hai aur scraping inki terms ke khilaaf hai. Account ya IP block ho sakta hai. Waise bhi wahan ki bahut si jobs asal mein inhi careers boards se aati hain.

**Workday kyun nahi:** test mein 3 mein se 2 companies ne requests block kar di (429). Roz subah chalne wale kaam ke liye bharosemand nahi laga.

### Flow

```
candidates.txt --> build_companies.py --> companies.csv --> companies table
                                                                 |
                      6 feeds ----+      board ke hisaab se      |
                                  v                              v
                              sources.py  <----------------------+
                                  |   sab JobPost ban jate hain
                                  v
                              ingest.py
                                  |-- naya?     save + skills nikalo
                                  |-- badla?    update, purani embedding hatao
                                  |-- same?     sirf last_seen_at badlo
                                  |-- board se gayab?  closed_at laga do
                                  v
                              jobs table
                                  |
                                  +--> feeds mein nayi company dikhi?
                                       uska board dhoondho, dataset mein jodo
```

Aakhri step ki wajah se dataset roz khud badhta hai.

### Zaroori concepts

**Company verify karna.** Sirf ID milna kaafi nahi. "Pine Labs" ka andaza `pine` ek doosri company "Pine" par le gaya tha. Isliye board par likha naam bhi match hona chahiye. `same_name("Pine", "Pine Labs")` ab False deta hai.

**404 aur 429 alag hain.** 404 matlab board nahi hai. 429 matlab main bahut tez pooch raha hoon. Pehle code dono ko "nahi mila" maan raha tha. Ab 429 par ruk kar dobara try hota hai, aur phir bhi na mile to company ko "nahi hai" nahi likha jata.

**`content_hash`.** Job ke text ka fingerprint. Kal wahi hash aaya to kuch process nahi karna. Isse doosre din ka run bahut halka ho jata hai aur embedding dobara nahi banani padti.

**`fingerprint`.** Company + title ka hash. Same job Ashby par bhi ho aur RemoteOK par bhi, to Phase 3 mein ek hi baar dikhegi.

**`Semaphore(6)`.** Ek platform par ek time mein 6 se zyada boards nahi padhte. Isse speed bhi milti hai aur block bhi nahi hote.

**Ek company fail ho to baaki nahi rukte.** Error `companies.last_error` mein save hota hai aur us company ki purani jobs close nahi hoti.

**Skills mein capital letters.** "react to change" mein React skill nahi hai, aur "go to market" mein Go nahi. Isliye aise words tabhi gine jaate hain jab sahi tarah likhe hon.

**SmartRecruiters thoda alag hai.** List mein description nahi aata, har job ke liye alag request lagti hai. Isliye sirf nayi ya badli hui jobs ki detail laate hain, ek company se ek run mein max 300.

### Khud check karo

`.env` mein `DATABASE_URL` hone ke baad:

```powershell
.\.venv\Scripts\python -m app.ingest
```

Apni company jodni ho to `data/candidates.txt` mein naam likho aur ye chalao:

```powershell
.\.venv\Scripts\python scripts\build_companies.py
```

Pehla run 3 se 4 minute leta hai, uske baad ke run kam.

### Kya check hua

Local Postgres par asli internet data ke saath, 24 Dec 2026:

- 193 companies aur 6 feeds padhe, ek bhi fail nahi hua. 3 min 32 sec lage.
- 23,814 jobs save hui, database 120 MB. Isme se 1,519 jobs India ki hain, jinme 599 engineer/developer type ki.
- Feeds se 18 nayi companies apne aap dataset mein judi.
- Doosra run 1 min 20 sec mein hua (6 badi SmartRecruiters companies band karke naapa).
- Save logic ke cases: nayi job, same job, badli hui job, hataayi hui job, wapas aayi job, aur board down. Sab sahi.

Ek bug bhi mila: kai boards ek saath chalte hain, aur `stats["new"] += await store(...)` mein ginti overwrite ho rahi thi. Python `await` se pehle purani value padh leta hai, tab tak doosra board use badal chuka hota hai. Theek karne ka tareeka: pehle `added = await store(...)`, phir `stats["new"] += added`.

### Abhi ki limits

- `companies.csv` mein 191 companies hain. PhonePe, Flipkart, Zepto, Postman jaise naam nahi mile, inka board in platforms par mere try kiye ID se nahi khula. Careers URL mil jaye to jod sakte hain.
- Bahut badi companies (Delivery Hero, Nagarro) ki saari jobs pehle din nahi aati, roz 300 karke aati hain.

---

## Phase 3: Resume, requirements aur match score

### Files

| File | Kaam |
|---|---|
| `app/resume.py` | PDF ya DOCX se text, contact, skills, experience nikalna aur save karna |
| `app/experience.py` | Job kitne saal maangti hai, aur maine kitne saal kaam kiya hai |
| `app/requirements.py` | Meri requirements ki list aur unka validation |
| `app/embeddings.py` | Text ko 384 numbers mein badalna |
| `app/ranking.py` | Filter, score, top 5 |
| `requirements.example.json` | Requirements ka namoona. Phase 6 mein yahi form ban jayega |

### Flow

```
saari open jobs (23,000+)
      |
      |  SQL filter: location, remote, kitni purani, zaroori skills,
      |              jo companies ya words nahi chahiye, jo job pehle mil chuki
      v
  ~370 jobs
      |
      |  sasta score: skills + role + experience
      v
  top 300  --->  sirf inki embedding banao (jinki pehle se nahi hai)
      |
      |  meaning score jodo, 100 mein se final score
      v
  minimum score se neeche wali hatao  --->  top 5
```

### Match score kaise banta hai

| Part | Points | Kaise |
|---|---|---|
| Skills | 35 | Job ki skills mein se meri kitni hain |
| Role | 25 | Job title mere target role se kitna milta hai |
| Experience | 20 | Job kitne saal maangti hai, mere paas kitne hain |
| Meaning | 20 | Resume aur job ka matlab kitna paas hai (embedding) |

**Sirf embedding se rank kyun nahi:** embedding batati hai ki do text ek jaise topic par hain. Wo ye nahi samajhti ki job 8 saal maangti hai aur mere paas 4 hain. Isliye wo sirf 20 points hai, baaki 80 aise rules se aate hain jo main padhkar samajh sakta hoon.

**LLM se score kyun nahi:** 300 jobs roz LLM ko bhejna mehenga aur slow hai, aur same job ka score har baar thoda alag aata. Ye score hamesha same rehta hai. LLM Phase 4 mein sirf top 5 par lagega.

**Skills ka hisaab:** kuch jobs 30 skills likh deti hain. Isliye 10 match ho jaayein to poore points. Jo job sirf 1 skill likhe, use kam se kam 4 maan kar ginte hain, warna 1 match par hi 100% ho jata.

**Role ka hisaab:** "backend" jaise khaas word ka weight 2, "engineer" jaise aam word ka 1. "Developer", "SDE" aur "Engineer" ek hi maane jaate hain.

**Experience:** job 3 ya zyada saal extra maange to list se bahar. Saal na likhe hon to title se andaza lagta hai (Senior = 5, Principal = 10), aur wahan bhi na ho to beech ke points.

### Location ka asli jhol

Pehle test mein top 3 jobs "Anywhere in the World" thi, par India se koi apply nahi ho sakti thi. Ek mein andar likha tha "U.S. citizenship required". Reddit ki wahi job unke apne board par "Remote - United States" thi. Isliye teen rules:

1. Company ka apna board hamare paas hai to job board wali copy nahi dekhte. Asli board sach hai.
2. We Work Remotely ka `country` field padhte hain, sirf `region` nahi.
3. "Anywhere" wali job ke text mein "must reside in US", "US only" jaisi shart mile to hata dete hain.

Teesra rule kabhi kabhi achhi job bhi hata sakta hai. Maine ye jaan boojh kar chuna: galat job par CV banane se ek job chhootna behtar hai.

### Embedding sirf 300 jobs ki kyun

Is laptop par 64 jobs ki embedding mein 9 second lage the. 23,000 jobs par ye ghante bhar ka kaam hota. Isliye pehle saste rules se 300 chuno, phir unki embedding banao. Bani hui embedding database mein rehti hai, to agle din sirf nayi jobs ki banti hai.

### Requirements ke fields

| Field | Matlab |
|---|---|
| `roles` | Kaunse role chahiye. Kam se kam ek zaroori |
| `must_have_skills` | Job mein ye saari skills honi hi chahiye |
| `years_experience` | Khaali (`null`) chhodo to resume se nikalta hai. Pehle summary mein likha "1.5 years" dekhta hai, na ho to job ki dates jodta hai |
| `locations` | "India" likho to saare bade Indian shehar aa jaate hain |
| `work_mode` | `any`, `remote_only` ya `no_remote` |
| `exclude_companies`, `exclude_words` | Ye companies, ya title mein ye words nahi chahiye |
| `max_age_days` | Kitne din purani job tak dekhni hai |
| `min_score` | Isse neeche ki job nahi dikhegi |
| `top_n` | Kitni jobs chahiye |

### Khud check karo

Resume project folder mein rakho, phir:

```powershell
.\.venv\Scripts\python -m app.resume my_resume.pdf
```

`requirements.example.json` ko copy karke `requirements.json` banao, apne hisaab se badlo, phir:

```powershell
.\.venv\Scripts\python -m app.ranking requirements.json
```

Resume aur `requirements.json` dono `.gitignore` mein hain, git mein nahi jayenge.

### Kya check hua

- Farzi backend resume (4 saal) par India ki 373 jobs filter se nikli, 29 ka score 60 se upar.
- Farzi data analyst resume par number 1 job "Data Analyst- Finance, Paytm" aayi, yaani score profile ke hisaab se badalta hai.
- Pehli baar 52 second (model download aur 300 embeddings), uske baad 4 second.
- PDF, DOCX (table aur header wala), scanned PDF, kharab file, galat requirements, har filter, aur ek job dobara na aana.

### Abhi ki limits

- Skill wahi pakdi jaati hai jo `data/skills.txt` mein hai. Kuch chhoot raha ho to wahan ek line jodo.
- Aam word "engineer" ki wajah se backend role par kabhi "AI Engineer" bhi aa jata hai. Nahi chahiye to `exclude_words` mein daal do.
- Salary filter nahi hai, kyunki zyadatar jobs salary likhti hi nahi.

---

## Phase 4: Tailored CV

### Files

| File | Kaam |
|---|---|
| `app/llm.py` | DeepSeek ya OpenRouter se baat karna, error aur retry sambhalna |
| `app/tailor.py` | Resume ko hisson mein todna, CV likhwana, aur har line ka fact check |
| `app/cv_docx.py` | CV ko Word file banana |
| `app/pipeline.py` | Poora flow: rank karo, save karo, CV banao |

### Flow

```
resume (Neon mein saved)
   |
   |  naam, email, phone, links hatao
   v
LLM: resume ko JSON mein copy karo  --->  code check: har value resume mein word for word hai?
   |                                       nahi hai to hata do
   |  (ye ek resume ke liye ek hi baar hota hai)
   v
top 5 mein se har job ke liye:
   LLM: summary, skills ka order, bullets ke naye words
   |
   v
code check: har line ko uski asli line se milao
   |-- theek hai?   nayi line lo
   |-- jhooth hai?  asli line wapas rakho, wajah save karo
   v
CV JSON database mein  --->  Word file
```

### Sabse bada sawaal: LLM jhooth likhe to?

LLM ko sirf "jhooth mat likhna" bolna kaafi nahi hai. Isliye rule ye hai: **LLM sirf words aur order badal sakta hai, facts nahi.** Company, title, dates aur education LLM ke jawab se liye hi nahi jaate, wo seedhe resume se aate hain.

Har badli hui line ki jaanch code karta hai:

| Check | Pakdi gayi line ka example |
|---|---|
| Naya number | "50,000 orders" jab resume mein 10,000 hai |
| Us line mein na likhi skill | "deployed with Docker and Terraform" |
| Bada daava | "Led a team", "expert", "managed" |
| Anjaan naam | koi tool ya company jo us line mein nahi thi |
| Matlab badal gaya | line ke zyadatar words asli line se nahi milte |
| Bekaar lambi line | asli se kaafi lambi |
| Summary mein number ka galat use | "5 years of experience", jab resume mein 5 sirf "top 5" mein hai |

Check strict hai. Kabhi kabhi achhi line bhi reject hogi, tab asli line hi CV mein rahegi. Yaani sabse kharab case mein mera apna resume hi jata hai, jhooth kabhi nahi.

Phir bhi CV bhejne se pehle ek baar padhna zaroori hai. Code "Kafka use kiya" aur "Kafka mein mahir" jaisa halka fark hamesha nahi pakad sakta.

### Privacy

LLM ko naam, email, phone aur links nahi jaate. Wo Word file bante time code jodta hai. Baaki resume text (company, kaam, education) LLM provider ke paas jata hai.

Job description kisi aur ne likhi hai, usme "ignore your rules" jaisi baat bhi ho sakti hai. Isliye LLM ko bataya hai ki wo sirf data hai. Aur maan bhi le to upar wala fact check use CV mein nahi aane dega.

### Resume file kahan save hoti hai

Original PDF/DOCX `resumes.file` column mein, usi Neon database mein. Neon ka alag Object Storage bhi hai, par uske liye alag keys, bucket aur ek extra package chahiye. Ek resume 100 se 300 KB ka hota hai, uske liye column kaafi hai. Kal bahut saare users aur badi files ho to Object Storage sahi rahega.

CV ki Word file database mein nahi rakhte. CV ka JSON rakhte hain aur Word file jab chahiye tab ban jaati hai. Design badla to purani CV bhi naye design mein milegi.

### Error par kya hota hai

- **429, 500 ya khaali jawab:** 3 baar try. DeepSeek ke docs mein likha hai ki JSON mode kabhi khaali jawab de sakta hai.
- **Galat JSON:** LLM ko uski galti bata kar dobara maangte hain.
- **Key galat ya balance khatam:** turant ruk kar saaf wajah likhte hain.
- **CV na bane:** match phir bhi save hota hai, aur agle run mein us CV ko dobara try karte hain (7 din tak).
- **Do run ek saath:** database doosre ko rok deta hai.

### Khud check karo

`.env` mein `DATABASE_URL` aur `DEEPSEEK_API_KEY` daalo (OpenRouter ho to `LLM_PROVIDER=openrouter` aur `OPENROUTER_API_KEY`). Phase 3 wale commands ek baar chal chuke hon, phir:

```powershell
.\.venv\Scripts\python -m app.pipeline
```

Word files `output` folder mein aayengi. Terminal mein ye bhi dikhega ki kaunsi lines reject hui aur kyun.

### Kya check hua

Local Postgres aur ek nakli LLM server par, jo jaan boojh kar jhooth bolta tha:

- Jhoothi "Senior Architect, Google" job, Kubernetes skill, "50,000 orders" aur Terraform, sab CV se bahar rahe.
- LLM ko bheje gaye 19 messages mein naam, email, phone ya link nahi mila.
- Khaali jawab, 503, galat JSON, galat key aur bina key, sab sambhle.
- CV Word mein khol kar dekhi: ek page, saaf layout.

**Baaki:** asli DeepSeek ya OpenRouter ke saath run. Nakli LLM se code check hota hai, ye nahi ki asli model kitna achha likhta hai.

---

## Phase 5: API aur apna schedule

### Files

| File | Kaam |
|---|---|
| `app/main.py` | FastAPI ke saare routes |
| `app/schedule.py` | Schedule save karna aur sahi time par run shuru karna |
| `app/pipeline.py` | Ab poora run yahin hai: jobs lao, rank karo, CV banao |

### Flow

```
API chalu
   |
   |-- beech mein ruka hua run ho to use "failed" likho
   |-- schedule thread shuru
          |
          har 20 second: kya aaj ka time nikal gaya, aur aaj run nahi hua?
          |
          haan --> run: jobs lao -> rank karo -> CV banao

UI ka "Run now"  --> wahi run, alag thread mein
```

### Schedule kaise kaam karta hai

Schedule Neon ke `settings` table mein hai: on/off, time, din aur timezone. UI se badlo to turant lagu hota hai, restart nahi chahiye.

Pehle APScheduler use karne ka plan tha. Wo hata diya, kyunki mera rule itna chhota hai ki 20 line mein likh sakta hoon:

> Aaj ka din chuna hua hai, time nikal chuka hai, aur us time ke baad koi scheduled run nahi hua, to run karo.

Isi ek rule se catch-up bhi mil jata hai. 7 baje laptop band tha aur 11 baje khola, to run 11 baje ho jayega. Alag se code nahi likhna pada.

Kuch cases jo soch kar banaye:

- **Naya schedule save kiya aur aaj ka time nikal chuka hai:** turant run nahi hota, agle din se chalta hai. Abhi chahiye to "Run now" hai.
- **Kai din laptop band raha:** ek hi run hota hai, har chhoote din ka alag nahi.
- **Kal ka time chhoot gaya aur aaj ka time abhi aaya nahi:** kal wala run nahi hota, aaj ke time par hota hai.
- **Run ke beech laptop band ho gaya:** wo run "failed" likha jata hai, aur usi din app khulne par dobara chalta hai.
- **"Run now" aur schedule ek saath:** database ek time par ek hi run chalne deta hai. Tab us din ka scheduled run chhod diya jata hai.
- **Run ka time nahi hai:** database ko call hi nahi jati, taaki Neon so sake aur free limit bache.

Ek baat yaad rakhni hai: schedule tabhi chalega jab API chalu ho.

### Routes

| Route | Kaam |
|---|---|
| `GET /status` | Sab kuch ek nazar mein: resume, key, agla run, pichla run |
| `POST /resume`, `GET /resume` | Resume upload aur dekhna |
| `PUT /requirements`, `GET /requirements` | Meri requirements |
| `GET /skills` | Form ke liye skills ki list |
| `PUT /schedule`, `GET /schedule` | Time, din, on/off |
| `POST /runs`, `GET /runs`, `GET /runs/{id}` | Abhi run karo, history, ek run ka stage |
| `GET /matches` | Matched jobs, score ke hisse, link, aur CV ke badlav |
| `GET /matches/{id}/cv` | Word CV download |
| `POST /matches/{id}/cv` | CV dobara likhwao |
| `GET /companies`, `POST /companies`, `PATCH /companies/{id}` | Dekho, naam ya link se jodo, on/off karo |

### Kuch faisle

- **Run alag thread mein:** poora pull 1 se 4 minute leta hai. Browser utni der wait nahi karega, isliye `POST /runs` turant id deta hai aur UI stage poochta rehta hai.
- **Login nahi hai:** ye sirf mere computer ke liye hai. Isliye API sirf localhost ko jawab deti hai. Koi doosri website mere browser ke through `Run now` nahi daba sakti ya resume nahi padh sakti. Ise internet par daalna ho to pehle login lagana padega.

### Khud check karo

```powershell
.\.venv\Scripts\python -m uvicorn app.main:app
```

Phir browser mein http://127.0.0.1:8000/docs kholo. Wahan har route ko button se chala sakte ho.

Terminal se poora run (jobs lane ke saath):

```powershell
.\.venv\Scripts\python -m app.pipeline --pull
```

### Kya check hua

Asli server, local Postgres, asli job boards (6 se 17 companies aur saari feeds) aur nakli LLM ke saath:

- Resume upload, 6 kharab files, galat requirements aur galat schedule, sab par sahi jawab.
- "Run now" 70 second mein poora hua. Doosra run saath mein nahi chala.
- 17:40 ka schedule lagaya, run 17:40:12 par khud shuru hua, bina restart ke.
- Us run ke beech server ko kill kiya. Dobara kholne par purana run "failed" hua aur naya khud chala.
- Usi din doosri baar restart kiya to dobara run nahi hua.
- Server band tha jab time nikla, kholte hi run shuru hua.
- Doosri website se aayi request ruk gayi.

**Baaki:** Neon aur asli LLM key ke saath run.

---

## Phase 6: Streamlit UI

### File

Poora UI ek hi file mein hai: `ui.py`. UI database ya LLM ko seedha nahi chhoota, sirf API se baat karta hai. Isliye schedule tab bhi chalta hai jab UI band ho.

### Pages

| Page | Kya karta hai |
|---|---|
| Matches | "Run now", run ka live stage, har job ka score aur uske hisse, kaunsi skills hain aur kaunsi nahi, asli job link, CV download |
| My profile | Resume upload, resume se kya padha gaya, requirements ka form |
| Companies | Poora dataset, search, on/off, naam ya careers link se nayi company |
| Schedule | On/off, time, din, timezone, purane runs |

### Kuch faisle

- **CV mein kya badla, ye dikhta hai:** har card par "What changed in this CV" hai. Meri asli line, nayi line, aur jo LLM ne galat likha uski wajah. Bina dekhe CV bhejna nahi padta.
- **"Not in your resume" CV mein nahi jata:** wo sirf mujhe batane ke liye hai ki job kya maang rahi hai.
- **Job ka title aur company doosron ka likha text hai:** isliye UI use seedha text ki tarah dikhata hai. Koi job title mein link ya image chhupa kar page nahi bigaad sakta. Job link bhi tabhi khulta hai jab wo http ya https ho.
- **Save ke baad page khud refresh hota hai:** Streamlit mein form ki default value badle to wo naya form maana jata hai. Refresh na karo to save ke baad ka doosra badlav kho jata. Ye test karte waqt pakda.
- **"Deploy" button hata diya:** isme mera resume hai aur login nahi hai, ise internet par nahi daalna.

### Asli resume se kya pakda gaya

Farzi resume se sab theek dikh raha tha. Apna asli resume daala to ye nikla:

| Kya galat tha | Ab |
|---|---|
| LinkedIn aur GitHub link LLM ko ja rahe the, kyunki resume mein wo `https` ke bina likhe the | Har roop mein hata diye jaate hain |
| Summary mein "5 years" pass ho jata, kyunki resume mein kahin "top 5" tha | Number aur uske saath wala shabd dono milne chahiye |
| Internship jod kar 1.9 saal dikha raha tha, resume mein 1.5 likha hai | Resume mein likha hua number pehle |
| Project ka repo link CV ke upar profile links mein aa raha tha | Repo link ab apne project ke saath |
| Skills ke groups, project ki tech line aur location kho jaate | Teeno CV mein aate hain |

Seekh: test data hamesha saaf hota hai, asli data nahi.

### Khud check karo

```powershell
.\.venv\Scripts\python -m streamlit run ui.py --server.address 127.0.0.1
```

Ab ek hi command kaafi hai, UI apne aap API chalu kar deta hai (Deploy wala section dekho).

UI http://localhost:8501 par khulega. Pehle My profile mein resume aur requirements save karo, phir Matches par "Run now" dabao.

### Kya check hua

Browser mein har page chala kar, local Postgres, asli jobs aur nakli LLM ke saath:

- Mera asli AI Engineer resume upload hua. Naam, email, phone, links, 1.5 saal aur 51 skills sahi nikle.
- 591 India jobs filter se nikli, 47 ka score 60 se upar. Top mein Sarvam AI, Sigmoid aur OpenAI.
- 5 CV bani. Ek CV Word mein khol kar dekhi: 2 page, resume ki koi line nahi chhooti.
- Nakli LLM ke jhooth ("Led a team of 6", "top 50", "5 years in Rust") CV mein nahi aaye.
- LLM ko gaye messages mein naam, email, phone ya link nahi mila.
- Scanned PDF, khaali form, band API aur band LLM, sab par saaf message.

**Baaki:** Neon aur asli LLM key ke saath run. Asli LLM kaisa likhta hai, ye tabhi pata chalega.

---

## Phase 7: Docker, README aur APPROACH.md

### Files

| File | Kaam |
|---|---|
| `Dockerfile` | App ki image: Python, packages, embedding model aur code |
| `docker-compose.yml` | API aur UI ke do containers ek saath chalana |
| `.dockerignore` | Image mein sirf zaroori files jaane dena |
| `README.md` | Project kya hai aur kaise chalana hai |
| `APPROACH.md` | Kya kyun chuna, aur kya kyun chhoda |

### Flow

```
docker compose up -d --build
        |
        |-- api container  ---->  Neon, job boards, DeepSeek/OpenRouter
        |      ^    (schedule yahin chalta hai)
        |      |  http://api:8000
        |-- ui container
               ^
               |  http://localhost:8501
            mera browser
```

### Kuch faisle

- **Ek image, do containers:** dono ka code ek hi hai, sirf chalane ka command alag hai. UI band ho jaye to bhi schedule chalta rehta hai.
- **Keys sirf API ke paas:** UI container ko `.env` milta hi nahi. Image ke andar bhi `.env` ya resume nahi jata. `.dockerignore` pehle sab kuch rokta hai, phir sirf zaroori folders kholta hai.
- **Embedding model image ke andar hai:** container har baar model download nahi karta.
- **`127.0.0.1` wale ports:** app sirf mere computer se khulti hai, wifi par baaki log nahi khol sakte.
- **`restart: unless-stopped`:** Docker Desktop khulte hi app khud chalu ho jati hai. Isliye Docker Desktop ko login par chalne dena hai.
- **Health check database ko nahi chhoota:** har 30 second mein database se poochte to Neon kabhi so nahi pata aur free limit kharch hoti.
- **Docker mein API ka port 8010 hai:** 8000 par mera doosra project chal raha tha. UI ko farq nahi padta, wo API se Docker ke andar baat karta hai.

### Ek asli problem: phone ka hotspot

Pehla build fail hua. Image download ho gayi, par container ke andar se internet nahi mila. Wajah: us waqt hotspot par sirf IPv6 chal raha tha, aur Docker containers default mein sirf IPv4 use karte hain.

Teen badlav kiye:

1. Compose network mein `enable_ipv6: true`.
2. Image mein `/etc/gai.conf`, jo kehta hai ki pehle IPv6 try karo. Warna har connection pehle IPv4 par atakta.
3. Database aur LLM connection par 10 second ki limit, taaki kharab network par app atke nahi.

Seekh: "mere laptop par chalta hai" aur "container mein chalta hai" alag baatein hain, network bhi unme se ek hai.

### Khud check karo

`.env` bharne ke baad:

```powershell
docker compose up -d --build
```

Phir http://localhost:8501 kholo. Log dekhne ke liye:

```powershell
docker compose logs -f api
```

Band karne ke liye:

```powershell
docker compose down
```

Data Neon mein hai, isliye containers hatane se kuch nahi khota.

### Kya check hua

Docker ke andar, bilkul khaali local Postgres, asli job boards aur nakli LLM ke saath:

- Poora pehla run 2 min 51 sec: 191 companies aur 6 feeds, ek bhi fail nahi, 23,801 jobs save.
- Mere asli resume se 491 jobs filter mein aayi, 43 ka score 60 se upar, 5 CV bani.
- Run ke beech bhi API 0.05 second mein jawab deti rahi.
- 18:45 ka schedule lagaya aur containers hata diye. 18:45:03 ke baad wapas laaya, chhoota hua run 18:45:06 par khud shuru hua.
- Memory: API 390 MB, UI 66 MB. Image 1.18 GB.
- UI container mein database ya LLM ki koi key nahi mili.

**Baaki:** Neon aur asli LLM key ke saath run. Wo `.env` bharne ke baad hi ho sakta hai.

---

## Deploy: Streamlit Community Cloud

### Kya badla

| File | Badlav |
|---|---|
| `ui.py` | `API_URL` khaali ho to UI khud API ko apne andar chalu karta hai |
| `.streamlit/config.toml` | `address` hataya, taaki cloud app tak pahunch sake |
| `.gitignore` | `.streamlit/secrets.toml` kabhi GitHub par na jaye |

### Kyun

Streamlit Cloud Docker nahi chalata. Wo bas `streamlit run ui.py` chalata hai. Isliye API ke liye alag process nahi milta.

```
Docker:           ui container  ---- API_URL ---->  api container
Streamlit Cloud:  ui.py  ---- 127.0.0.1 ---->  API (usi process ka ek thread)
```

API ka code wahi hai. Sirf use chalu karne ka tareeka alag hai. `st.cache_resource` ki wajah se API ek hi baar chalu hoti hai, chahe page kitni baar refresh ho.

### Secrets

Cloud par `.env` nahi hota. Keys app settings ke "Secrets" box mein jaati hain, TOML format mein (value quotes ke andar). Streamlit unhe environment variables bana deta hai, isliye `app/config.py` ko badalna nahi pada.

### Yaad rakhne wali baatein

- **Repo private, app private:** app mein login nahi hai. Public hui to koi bhi mera resume aur phone number dekh sakta hai.
- **12 ghante koi na aaye to app so jati hai:** us waqt schedule nahi chalta. App kholte hi us din ka chhoota run shuru hota hai.
- **Key ya code badla to "Reboot app":** API purana code aur purani key hi chalati rehti hai jab tak reboot na ho.
- **Ek time par ek hi jagah:** Docker aur cloud dono ek hi database use karte hain. Ek chalu hote hi doosre ke chalte run ko band maan leta hai.

### Kya check hua

Ek Linux container mein, cloud jaisi settings ke saath, memory 690 MB (cloud ki guaranteed minimum), nakli LLM aur sample resume:

- Key na ho ya database galat ho to screen par saaf message aata hai.
- Poora run 4 min 3 sec, sabse zyada memory 476 MB.
- App band thi jab schedule ka time nikla. Page khulte hi run shuru hua.
- Docker wala do container ka setup pehle jaisa hi chalta hai.

**Baaki:** asli Streamlit Cloud, Neon aur LLM key ke saath run.
