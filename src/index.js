// Cloudflare Worker for Rakuten product search with Japanese text analysis
export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    
    // CORS headers
    const corsHeaders = {
      'Access-Control-Allow-Origin': '*',
      'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type',
      'Content-Type': 'application/json; charset=utf-8'
    };

    if (request.method === 'OPTIONS') {
      return new Response(null, { headers: corsHeaders });
    }

    try {
      switch (url.pathname) {
        case '/':
          return new Response(JSON.stringify(getApiDocs(), null, 2), { headers: corsHeaders });
        case '/search':
          return await handleSearch(request, corsHeaders);
        case '/analyze':
          return await handleAnalysis(request, corsHeaders);
        case '/health':
          return new Response('OK', { headers: corsHeaders });
        default:
          return new Response('Not Found', { status: 404, headers: corsHeaders });
      }
    } catch (error) {
      return new Response(
        JSON.stringify({ error: error.message }), 
        { status: 500, headers: corsHeaders }
      );
    }
  }
};

function getApiDocs() {
  return {
    name: "楽天商品検索・語彙分析API",
    version: "1.0.0",
    endpoints: {
      "/search": {
        method: "POST",
        description: "楽天商品検索",
        parameters: {
          keywords: "検索キーワード配列",
          maxPages: "最大ページ数 (デフォルト: 1)",
          analyzeText: "テキスト分析を行うか (デフォルト: true)"
        },
        example: {
          keywords: ["iPhone", "スマートフォン"],
          maxPages: 2,
          analyzeText: true
        }
      },
      "/analyze": {
        method: "POST",
        description: "日本語テキスト語彙分析",
        parameters: {
          text: "分析するテキスト"
        }
      }
    }
  };
}

async function handleSearch(request, corsHeaders) {
  const body = await request.json();
  const { keywords = [], maxPages = 1, analyzeText = true } = body;

  if (!keywords.length) {
    return new Response(
      JSON.stringify({ error: "Keywords are required" }), 
      { status: 400, headers: corsHeaders }
    );
  }

  const results = [];
  let allText = "";

  for (const keyword of keywords) {
    console.log(`Searching keyword: ${keyword}`);
    const items = await searchKeyword(keyword.trim(), maxPages);
    results.push(...items);

    if (analyzeText) {
      allText += " " + items.map(item => `${item.title} ${item.description || ""}`).join(" ");
    }
  }

  const response = {
    totalProducts: results.length,
    keywords,
    products: results
  };

  if (analyzeText && allText.trim()) {
    response.textAnalysis = analyzeJapaneseText(allText);
  }

  return new Response(JSON.stringify(response, null, 2), { headers: corsHeaders });
}

async function handleAnalysis(request, corsHeaders) {
  const body = await request.json();
  const { text = "" } = body;

  if (!text) {
    return new Response(
      JSON.stringify({ error: "Text is required" }), 
      { status: 400, headers: corsHeaders }
    );
  }

  const analysis = analyzeJapaneseText(text);
  return new Response(JSON.stringify(analysis, null, 2), { headers: corsHeaders });
}

async function searchKeyword(keyword, maxPages = 1) {
  const items = [];
  
  for (let page = 1; page <= maxPages; page++) {
    try {
      const url = buildSearchUrl(keyword, page);
      console.log(`Requesting: ${url}`);
      
      const response = await fetch(url, {
        headers: {
          'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1',
          'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
          'Accept-Language': 'ja,en-US;q=0.9,en;q=0.8',
          'Referer': 'https://search.rakuten.co.jp/',
        },
        cf: {
          cacheEverything: true,
          cacheTtl: 300 // 5 minutes cache
        }
      });

      if (!response.ok) {
        console.log(`Request failed: ${response.status}`);
        break;
      }

      const html = await response.text();
      const pageItems = extractItemsFromHtml(html, keyword);
      items.push(...pageItems);
      
      console.log(`Page ${page}: Found ${pageItems.length} products`);
      
      // Add delay between requests
      if (page < maxPages) {
        await new Promise(resolve => setTimeout(resolve, 1000));
      }
      
    } catch (error) {
      console.log(`Error on page ${page}: ${error.message}`);
      break;
    }
  }
  
  return items;
}

function buildSearchUrl(keyword, page = 1) {
  const encodedKeyword = encodeURIComponent(keyword);
  if (page === 1) {
    return `https://search.rakuten.co.jp/search/mall/${encodedKeyword}/`;
  } else {
    return `https://search.rakuten.co.jp/search/mall/${encodedKeyword}/?p=${page}`;
  }
}

function extractItemsFromHtml(html, keyword) {
  const items = [];
  
  try {
    // Simple regex-based extraction for Rakuten products
    // Look for product data in JSON format embedded in the page
    const dataRegex = /data-track-itemid="([^"]+)"/g;
    const titleRegex = /<h2[^>]*class="[^"]*title[^"]*"[^>]*>([^<]+)</gi;
    const priceRegex = /data-track-price="([^"]+)"/g;
    const linkRegex = /href="(https:\/\/item\.rakuten\.co\.jp[^"]+)"/g;
    const imageRegex = /<img[^>]+src="([^"]+)"[^>]*alt="([^"]*)"/g;

    // Extract titles
    const titles = [];
    let titleMatch;
    while ((titleMatch = titleRegex.exec(html)) !== null) {
      titles.push(titleMatch[1].trim());
    }

    // Extract links
    const links = [];
    let linkMatch;
    while ((linkMatch = linkRegex.exec(html)) !== null) {
      links.push(linkMatch[1]);
    }

    // Extract prices
    const prices = [];
    let priceMatch;
    while ((priceMatch = priceRegex.exec(html)) !== null) {
      prices.push(priceMatch[1]);
    }

    // Extract item IDs
    const itemIds = [];
    let idMatch;
    while ((idMatch = dataRegex.exec(html)) !== null) {
      itemIds.push(idMatch[1]);
    }

    // Extract images
    const images = [];
    let imageMatch;
    while ((imageMatch = imageRegex.exec(html)) !== null) {
      images.push({
        url: imageMatch[1],
        alt: imageMatch[2]
      });
    }

    // Combine data
    const maxItems = Math.max(titles.length, links.length, prices.length);
    for (let i = 0; i < maxItems && i < 30; i++) { // Limit to 30 items per page
      const item = {
        keyword,
        title: titles[i] || "No title",
        productUrl: links[i] || "",
        price: prices[i] || "",
        itemId: itemIds[i] || "",
        imageUrl: images[i]?.url || "",
        imageAlt: images[i]?.alt || "",
        description: titles[i] || ""
      };
      
      if (item.title !== "No title" || item.productUrl) {
        items.push(item);
      }
    }

  } catch (error) {
    console.log(`HTML parsing error: ${error.message}`);
  }

  return items;
}

function analyzeJapaneseText(text) {
  try {
    // 1. Unicode normalization
    text = text.normalize("NFKC");
    
    // 2. Clean text - remove [PR] tags and decorative symbols
    text = text.replace(/\[PR\]/g, " ");
    text = text.replace(/[\/・｜|]/g, " ");
    text = text.replace(/「[^」]*」/g, " ");
    text = text.replace(/\(?0\d{1,4}\-?\d{2,4}\-?\d{3,4}\)?/g, " ");
    
    // Replace punctuation with spaces
    const punctPattern = /[\,\.\!\?\:\;\(\)\[\]\{\}\<\>～〜\-\—\^\*\+\=\"\"\'\'\"\"\&\_◆■★…　]/g;
    text = text.replace(punctPattern, " ");
    
    // 3. Split by whitespace
    let tokens = text.split(/\s+/).filter(t => t.trim());
    
    // 4. Clean each token
    tokens = tokens.map(token => {
      token = token.trim();
      token = token.replace(/^[\.\,\!\?\:\;]+|[\.\,\!\?\:\;]+$/g, "");
      return token;
    });
    
    // 5. Filter meaningful tokens
    tokens = tokens.filter(token => {
      if (!token) return false;
      if (token.toUpperCase() === "PR") return false;
      if (/^[A-Za-z0-9]$/.test(token)) return false;
      if (/^[\-\=\+\&\@\#\$\%\~]+$/.test(token)) return false;
      return true;
    });
    
    // 6. Calculate unigram frequency
    const unigramCounts = {};
    tokens.forEach(token => {
      unigramCounts[token] = (unigramCounts[token] || 0) + 1;
    });
    
    const totalTokens = tokens.length;
    const unigrams = Object.entries(unigramCounts)
      .map(([token, count]) => ({
        token,
        count,
        frequency: Math.round((count / totalTokens) * 10000) / 10000
      }))
      .sort((a, b) => b.count - a.count)
      .slice(0, 100); // Top 100
    
    // 7. Calculate bigrams
    const bigramCounts = {};
    for (let i = 0; i < tokens.length - 1; i++) {
      const bigram = `${tokens[i]} ${tokens[i + 1]}`;
      bigramCounts[bigram] = (bigramCounts[bigram] || 0) + 1;
    }
    
    const bigrams = Object.entries(bigramCounts)
      .map(([bigram, count]) => ({ bigram, count }))
      .sort((a, b) => b.count - a.count)
      .slice(0, 50); // Top 50
    
    return {
      summary: {
        totalTokens,
        uniqueTokens: Object.keys(unigramCounts).length,
        analyzedTextLength: text.length
      },
      unigrams,
      bigrams
    };
    
  } catch (error) {
    console.log(`Text analysis error: ${error.message}`);
    return {
      error: `Text analysis failed: ${error.message}`,
      summary: {
        totalTokens: 0,
        uniqueTokens: 0,
        analyzedTextLength: text ? text.length : 0
      },
      unigrams: [],
      bigrams: []
    };
  }
}