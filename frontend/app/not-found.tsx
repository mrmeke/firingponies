import Link from "next/link";

export default function NotFound() {
  return (
    <section className="panel">
      <h1>Not found</h1>
      <p>That race or horse is not in the database, or its card is not public yet.</p>
      <p>
        <Link href="/">Back to the races</Link>
      </p>
    </section>
  );
}
