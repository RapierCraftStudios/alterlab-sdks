import { AlterLab } from 'alterlab';

async function main() {
  const client = new AlterLab({ apiKey: process.env.ALTERLAB_API_KEY });

  // Light scraping
  const result = await client.scrapeLight({ url: 'https://example.com' });
  console.log(`Content length: ${result.content.length}`);

  // Check usage
  const usage = await client.getUsage();
  console.log(`Credits remaining: ${usage.credits_available}`);
}

main().catch(console.error);
