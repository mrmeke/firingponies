"use client";

export default function Failed({ reset }: { error: Error; reset: () => void }) {
  return (
    <section className="panel">
      <h1>This page could not load</h1>
      <p>The data service may be stopped. Start it with <code>fp serve</code>, then try again.</p>
      <div>
        <button className="btn" onClick={reset}>
          Try again
        </button>
      </div>
    </section>
  );
}
