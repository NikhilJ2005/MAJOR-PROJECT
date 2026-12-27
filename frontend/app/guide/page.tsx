import type { Metadata } from "next";
import Link from "next/link";
import { Logo } from "@/components/Login";
import { IDEAS } from "@/lib/ideas";
import { GLOSSARY } from "@/lib/glossary";

export const metadata: Metadata = {
  title: "Guide · VibeStack",
  description: "How to build, understand, change and download an app with VibeStack.",
};

const SECTIONS: [string, string][] = [
  ["start", "Quick start"],
  ["prompt", "Write a good description"],
  ["ideas", "Descriptions to start from"],
  ["design", "Read the architecture"],
  ["app", "Use your app"],
  ["change", "Make changes"],
  ["agents", "What the agents do"],
  ["download", "Download and run the code"],
  ["problems", "When something goes wrong"],
  ["words", "Words you will see"],
];

const code = "rounded bg-ink-800 px-1.5 py-0.5 font-mono text-[0.85em] text-ink-50";

/** Everything a first-time visitor needs, on one page. Public: no login. */
export default function Guide() {
  return (
    <div className="min-h-screen">
      <header className="flex h-14 items-center gap-4 border-b border-ink-800 px-5">
        <Link href="/" aria-label="VibeStack home"><Logo /></Link>
        <Link href="/" className="ml-auto rounded-lg bg-signal-400 px-4 py-1.5 text-sm font-semibold text-ink-950 hover:bg-signal-300">Open VibeStack</Link>
      </header>
      <div className="mx-auto grid max-w-6xl gap-x-14 px-5 pb-24 pt-10 lg:grid-cols-[210px_minmax(0,1fr)]">
        <nav aria-label="On this page" className="mb-10 lg:sticky lg:top-8 lg:mb-0 lg:self-start">
          <ul className="flex flex-wrap gap-x-4 gap-y-2 text-sm lg:block lg:space-y-2.5">
            {SECTIONS.map(([id, title]) => <li key={id}><a href={`#${id}`} className="text-ink-200 hover:text-signal-200">{title}</a></li>)}
          </ul>
        </nav>
        <main className="min-w-0 space-y-16 text-ink-100">
          <div>
            <h1 className="font-display text-4xl font-bold tracking-tight text-ink-50 sm:text-5xl">How to use VibeStack</h1>
            <p className="mt-4 max-w-2xl text-lg leading-relaxed text-ink-200">
              You describe an app or pick one. Eight AI agents design it, write the code, test it and fix what breaks. You get a real web app
              with a database, logins and sample data.
            </p>
          </div>

          <Section id="start">
            <Steps items={[
              ["Get in", <>Press <b>Try it now as a guest</b>. There is nothing to type, and a clinic app starts building for you. An account keeps your projects in every browser; any made-up email works, and no email is ever sent.</>],
              ["Choose how to start", <>Press the logo to reach the start page. <b>Pick a complete app</b> gives you a finished product in about a minute. <b>Describe your own</b> takes a few minutes and builds what you write.</>],
              ["Check the design", <>Before your own app is built, you see its data, its rules and who may do what. Change what you like, then press <b>Approve and build</b>.</>],
              ["Use it", <>The app opens in the page. Its sign-in screen has one button for every role, so you can look at it as an admin, a doctor or a patient.</>],
              ["Change it", <>Type what should be different in the chat on the left. The agents build version 2, and version 1 is kept.</>],
            ]} />
            <Shot name="start" alt="The start page with eight complete apps to choose from" width={1300} height={820} />
          </Section>

          <Section id="prompt">
            <P>The agents build what you write, so the rules matter most. A good description answers four questions:</P>
            <dl className="mt-4 grid gap-x-8 gap-y-4 sm:grid-cols-2">
              {([
                ["Who uses it?", "Name every kind of user: guests, front desk, housekeeping."],
                ["What does it keep track of?", "Rooms, stays, invoices. Mention the details you care about, such as a price or a capacity."],
                ["Which steps does the work go through?", "A stay goes from booked to checked in to checked out."],
                ["What must never happen?", "A room is never booked twice for the same night. Guests never see each other’s invoices."],
              ] as const).map(([q, a]) => <div key={q}><dt className="font-medium text-ink-50">{q}</dt><dd className="mt-0.5 text-ink-200">{a}</dd></div>)}
            </dl>
            <div className="mt-6 grid gap-4 md:grid-cols-2">
              <Example good={false} text="A hotel booking app." why="The agents have to guess the roles, the steps and the rules. You get a simple list of rooms and bookings." />
              <Example good text={"A hotel reservation system. Guests book a stay, the front desk checks them in and out.\nA room cannot be booked twice for overlapping dates. Checking out creates the invoice. Guests see only their own reservations."} why="Every sentence becomes a role, a step or a rule, and every rule gets a test." />
            </div>
            <P>Numbers and exact cases work best: “at most 3 books per member” beats “a limited number of books”.</P>
          </Section>

          <Section id="ideas">
            <P>Six complete descriptions. Open one, press <b>Start with this</b>, and change what you want to be different.</P>
            <div className="mt-4 divide-y divide-ink-800 rounded-xl border border-ink-800">
              {IDEAS.map((i) => (
                <details key={i.id} className="group px-5 py-4">
                  <summary className="flex cursor-pointer list-none items-center gap-3 font-medium text-ink-50">
                    <span aria-hidden>{i.icon}</span>{i.title}<span className="ml-auto text-ink-300 transition group-open:rotate-90" aria-hidden>›</span>
                  </summary>
                  <p className="mt-3 whitespace-pre-line text-sm leading-relaxed text-ink-200">{i.prompt}</p>
                  <a href={`/?idea=${i.id}`} className="mt-4 inline-block rounded-lg border border-signal-400/60 px-4 py-1.5 text-sm font-medium text-signal-200 hover:bg-signal-400/10">Start with this</a>
                </details>
              ))}
            </div>
          </Section>

          <Section id="design">
            <P>Every app has a design, and you can read it before anything is built. Open a complete app on the start page, or the <b>Design</b> tab of a project.</P>
            <Shot name="design" alt="The architecture of the class booking app: its tables, how they connect and the status flows" width={1300} height={900} />
            <dl className="mt-6 space-y-4">
              {([
                ["The data diagram", "Every box is a table, such as Booking or Member. A line joins a yellow field to the table it points to: each booking belongs to one member and one class."],
                ["Status flows", "The steps a record can go through. The app refuses every step without an arrow, so a cancelled booking cannot be checked in."],
                ["Who can do what", "Which role sees, adds and changes which records. Private records are visible only to their owner and the staff who work with them. For anybody else they do not exist."],
                ["Rules", "What each action checks before it changes anything. Actions that touch several records do everything or nothing: a payment never leaves one account without reaching the other."],
              ] as const).map(([t, d]) => <div key={t}><dt className="font-medium text-ink-50">{t}</dt><dd className="mt-0.5 leading-relaxed text-ink-200">{d}</dd></div>)}
            </dl>
            <P>While a build waits for you, you can edit the design directly: switch roles on and off, add features such as an audit log, or describe a change in words and get a new design.</P>
          </Section>

          <Section id="app">
            <Shot name="app" alt="A finished clinic app with its dashboard, next to the list of things to try" width={1300} height={820} />
            <ul className="mt-6 list-disc space-y-2 pl-5 leading-relaxed text-ink-200">
              <li><b className="text-ink-50">Sign in with one click.</b> Every role has a button. Admin sees everything.</li>
              <li><b className="text-ink-50">Switch people with “View as”</b> in the app’s menu, to see what each role may see and do.</li>
              <li><b className="text-ink-50">Click a row</b> to open its page: its progress, everything linked to it and its history. The button in the corner is the next step.</li>
              <li><b className="text-ink-50">Try to break a rule.</b> Book a full class, or pay more than the amount due. The app says why it refuses.</li>
              <li><b className="text-ink-50">Open it in two tabs.</b> A change in one shows up in the other by itself.</li>
              <li><b className="text-ink-50">Restart</b> brings back the original sample data. An app nobody uses for 20 minutes goes to sleep; the next click wakes it, with your data.</li>
            </ul>
          </Section>

          <Section id="change">
            <P>Write a change the way you would tell a colleague. One or two changes at a time give the best result.</P>
            <ul className="mt-4 space-y-2">
              {["Add reviews: a patient can rate a completed visit from 1 to 5 stars, once.", "Patients may cancel a visit only until 24 hours before it starts. Receptionists may always cancel.", "Show the invoice total in euros and call customers “guests”."].map((t) => (
                <li key={t} className="rounded-lg border border-ink-800 bg-ink-900/60 px-4 py-2.5 text-ink-100">{t}</li>
              ))}
            </ul>
            <ul className="mt-5 list-disc space-y-2 pl-5 leading-relaxed text-ink-200">
              <li>Every change makes a new version. <b className="text-ink-50">Make current</b> goes back to an earlier one.</li>
              <li>You approve the changed design first, just like the first time.</li>
              <li><b className="text-ink-50">Rules</b>, above the chat, holds things that are true for every build of a project, such as “Prices are in euros”.</li>
            </ul>
          </Section>

          <Section id="agents">
            <P>Each agent has one job and hands its work to the next. If a test fails, the app goes back to be repaired until every test passes, or until repairs stop helping.</P>
            <div className="mt-5 overflow-x-auto rounded-xl border border-ink-800">
              <table className="w-full min-w-[560px] text-left text-sm">
                <thead className="border-b border-ink-800 text-ink-300"><tr><th className="px-4 py-2.5 font-medium">Agent</th><th className="px-4 py-2.5 font-medium">What it does</th></tr></thead>
                <tbody>
                  {([
                    ["Architect", "turns your description into a design, and writes tests for its rules before any code exists"],
                    ["Planner", "lists every file and the order to write them in"],
                    ["Code Generator", "writes the business rules and the look of the app on top of code that is already verified"],
                    ["Validator", "starts the app in a sandbox and runs every test, including attempts to break the rules"],
                    ["Error Classifier", "works out what failed and in which file"],
                    ["Reflector", "reads the error, repairs the code and runs the failing tests again"],
                    ["Packager", "sets up the database and packs the code"],
                    ["Circuit Breaker", "stops the build when repairs no longer help, and explains why"],
                  ] as const).map(([n, d]) => <tr key={n} className="border-b border-ink-800/60 last:border-0"><td className="whitespace-nowrap px-4 py-2.5 font-medium text-ink-50">{n}</td><td className="px-4 py-2.5 text-ink-200">{d}</td></tr>)}
                </tbody>
              </table>
            </div>
            <P>Switch to <b>Engineer view</b> to see the code while it is written, the test results, and every bug with the exact fix. <b>What happened</b> tells the same story in plain words.</P>
          </Section>

          <Section id="download">
            <P><b>Download code</b> gives you the whole project as a zip: the web app, the API, the database set-up and the tests. It is ordinary code without a link back to VibeStack. You need Python 3.11 or newer.</P>
            <Code title="Run it on your computer" lines={["cp .env.example .env", "make install", "make dev"]} />
            <P>Then open <span className={code}>http://localhost:8000</span>. The same demo accounts and sample data are there. On Windows, run these in WSL or copy the commands from the <span className={code}>Makefile</span>.</P>
            <Code title="Run it for real, with Docker and Postgres" lines={["export SECRET_KEY=$(python -c \"import secrets; print(secrets.token_urlsafe(48))\")", "make docker"]} />
            <P>The project’s own README lists every setting, role and endpoint. <span className={code}>make test</span> runs all the tests.</P>
          </Section>

          <Section id="problems">
            <dl className="divide-y divide-ink-800">
              {([
                ["“You are in line”", "Other people are building right now. Your build starts by itself, and you can close the page meanwhile."],
                ["The build waits and nothing happens", "It probably waits for you. Open the Design tab and press Approve and build."],
                ["“Stopped before it worked”", "The agents could not repair everything. Press Keep fixing to let them continue. If the same rule fails again, describe that rule more exactly, or ask to remove it."],
                ["The app misses something you asked for", "Ask for it in the chat as one clear sentence with the exact rule. Check the Design tab first: what is not in the design is not built."],
                ["A button is missing in the app", "Buttons only show when the step is possible for that record and allowed for your role. Try “View as” with another role, or open a record with another status."],
                ["“This record does not exist, or you may not see it”", "It is private to somebody else. That is the app protecting it. Sign in as its owner or as an admin."],
                ["The app says it is closed, or stops answering", "Go back to the project and press Restart above the app."],
                ["“Daily limit reached”", "Every build uses AI, so guests and accounts have a number of builds a day. An account has more than a guest."],
              ] as const).map(([q, a]) => <div key={q} className="py-4 first:pt-0"><dt className="font-medium text-ink-50">{q}</dt><dd className="mt-1 leading-relaxed text-ink-200">{a}</dd></div>)}
            </dl>
          </Section>

          <Section id="words">
            <dl className="grid gap-x-8 gap-y-4 sm:grid-cols-2">
              {GLOSSARY.map((g) => <div key={g.term}><dt className="font-medium text-ink-50">{g.term}</dt><dd className="mt-0.5 text-sm leading-relaxed text-ink-200">{g.meaning}</dd></div>)}
            </dl>
          </Section>
        </main>
      </div>
    </div>
  );
}

function Section({ id, children }: { id: string; children: React.ReactNode }) {
  return (
    <section id={id} className="scroll-mt-8">
      <h2 className="mb-4 font-display text-2xl font-bold text-ink-50">{SECTIONS.find(([key]) => key === id)?.[1]}</h2>
      {children}
    </section>
  );
}

const P = ({ children }: { children: React.ReactNode }) => <p className="mt-4 max-w-[70ch] leading-relaxed text-ink-200 first-of-type:mt-0 [&_b]:font-medium [&_b]:text-ink-50">{children}</p>;

function Steps({ items }: { items: [string, React.ReactNode][] }) {
  return (
    <ol className="space-y-5">
      {items.map(([title, text], i) => (
        <li key={title} className="flex gap-4">
          <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-signal-400 text-sm font-bold text-ink-950">{i + 1}</span>
          <div><p className="font-medium text-ink-50">{title}</p><p className="mt-0.5 max-w-[65ch] leading-relaxed text-ink-200 [&_b]:font-medium [&_b]:text-ink-50">{text}</p></div>
        </li>
      ))}
    </ol>
  );
}

function Shot({ name, alt, width, height }: { name: string; alt: string; width: number; height: number }) {
  // eslint-disable-next-line @next/next/no-img-element -- a static export has no image server
  return <img src={`/guide/${name}.webp`} alt={alt} width={width} height={height} loading="lazy" className="mt-6 h-auto w-full rounded-xl border border-ink-700" />;
}

function Example({ good, text, why }: { good: boolean; text: string; why: string }) {
  return (
    <div className={`rounded-xl border p-4 ${good ? "border-emerald-400/40" : "border-ink-700"}`}>
      <p className={`text-sm font-medium ${good ? "text-emerald-300" : "text-ink-300"}`}>{good ? "Strong" : "Weak"}</p>
      <p className="mt-2 whitespace-pre-line leading-relaxed text-ink-50">{text}</p>
      <p className="mt-3 text-sm leading-relaxed text-ink-300">{why}</p>
    </div>
  );
}

function Code({ title, lines }: { title: string; lines: string[] }) {
  return (
    <figure className="mt-5">
      <figcaption className="text-sm font-medium text-ink-50">{title}</figcaption>
      <pre className="mt-2 overflow-x-auto rounded-xl border border-ink-800 bg-ink-900 p-4 font-mono text-sm leading-relaxed text-ink-100">{lines.join("\n")}</pre>
    </figure>
  );
}
