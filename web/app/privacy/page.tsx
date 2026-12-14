import Link from "next/link";
import { PageHeader } from "@/components/ui";

export const metadata = { title: "Privacy · NPS Tracker" };

export default function PrivacyPage() {
  return (
    <div className="max-w-2xl text-[14px] leading-relaxed space-y-4">
      <PageHeader title="Privacy" subtitle="What this site keeps about you, and why" />
      <section className="space-y-2">
        <h2 className="font-semibold">Without an account</h2>
        <p>You can use every page and the Portfolio X-ray without signing in. Amounts you type into the X-ray are sent to the server only to work out the result and are not stored.</p>
      </section>
      <section className="space-y-2">
        <h2 className="font-semibold">With a Google account</h2>
        <p>Google tells this site your name, email address and profile picture, and nothing else (no contacts, no Drive, no Gmail). We keep:</p>
        <ul className="list-disc pl-5 space-y-1">
          <li>your name, email and picture, so you can see who is signed in;</li>
          <li>what you choose to save: portfolios (fund, share or coin names and amounts), saved screens, watchlists and alerts;</li>
          <li>a sign-in record (a scrambled form of your session cookie, when it expires, and your browser&apos;s name), so you stay signed in.</li>
        </ul>
        <p>Don&apos;t enter account numbers, PAN, folio numbers or anything else that identifies you: the X-ray needs only names and amounts.</p>
      </section>
      <section className="space-y-2">
        <h2 className="font-semibold">Your choices</h2>
        <p>On <Link className="underline" href="/account">Your data</Link> you can download everything you saved, or delete your account and all of it at once.</p>
      </section>
      <section className="space-y-2">
        <h2 className="font-semibold">Where the numbers come from</h2>
        <p>Fund holdings and NAVs come from the funds&apos; own published monthly portfolios, NPS Trust and AMFI. Nothing here is investment advice.</p>
      </section>
    </div>
  );
}
