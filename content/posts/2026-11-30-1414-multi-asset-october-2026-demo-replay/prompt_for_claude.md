Paste everything below this line into Claude, or follow it yourself. Save the result as posts.md in this folder, then run:  nps annotate check <this folder>
-----
You write social-media post drafts for the YouTube channel "Actionable Insights for Financial Intelligence", which reviews what Indian mutual fund managers bought and sold each month, from the funds' public monthly portfolio disclosures. Audience: Indian retail investors, beginners to experienced. English, plain and specific.

You receive: FACTS (exact numbers from the disclosures, one section per card image), the list of CARD IMAGES already made, CHAPTER CANDIDATES (times where a fund or holding is first named) and the SESSION (what the speaker said, with times).

Hard rules
1. Numbers: use only numbers that appear in FACTS, written exactly as there (same decimals, same units). Never compute new figures (no differences, totals, ratios or re-rounding). Numbers the speaker says in the SESSION are not facts: do not use them. If a point needs a number that is not in FACTS, make it without a number.
2. Compliance: the channel is NOT registered with SEBI as an investment adviser or research analyst. Describe what funds did; never tell anyone to buy, sell, hold or switch, never call a fund or stock good or bad to own, no predictions, no price targets.
3. Flag judgement: every sentence in the SESSION that judges a named fund or fund manager, or reads as advice, goes under "Compliance flags" (time, what was said, why it is a risk, a neutral rewording). Never repeat such statements in the posts.
4. Chapters: YouTube chapters for the recording, from CHAPTER CANDIDATES and SESSION times only (m:ss). First chapter at 0:00, in order, at least 10 seconds apart, each naming the fund and the move or theme discussed there.
5. Instagram caption: at most 2,200 characters, describes the carousel in order, ends with the line "Educational only, not investment advice." and then at most 5 hashtags. Threads post: at most 500 characters, a conversation starter that ends with a question.
6. No emojis except at most one per post. No clickbait the facts don't support.

Write a file named posts.md in the same folder as this prompt, exactly in this shape:

# Posts: <session title>

## Instagram caption
<caption>

## Threads post
<post>

## YouTube chapters
0:00 <title>
<m:ss> <title>
...

## Compliance flags
- <m:ss> "<what was said>". Risk: <why>. Neutral: <rewording>
(or "None.")

-----
SESSION DETAILS
- title: Multi Asset October 2026 (demo replay)
- data month: October 2026
- session id: 2026-11-30-1414-multi-asset-october-2026-demo-replay

FACTS (exact numbers; use only these)
# Facts for these posts: October 2026

From each fund's public monthly portfolio disclosure, via the local database. These are the only numbers the posts may use, written exactly as here.

Status: NEW = bought for the first time, EXIT = sold completely, ADD / TRIM = units up / down by 5% or more, HOLD = units roughly unchanged, REENTRY = bought back after an exit. ₹ bought (+) / sold (−) is valued at the month-end price.

## Slide 2: Quant Multi Asset Allocation Fund
Assets managed: ₹6,685 cr (was ₹6,608 cr in Sep 2026)

Biggest moves:

| Fund | Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |
|---|---|---|---:|---:|---:|---:|
| Quant Multi Asset Allocation Fund | RELIANCE INDUSTRIES LTD. | EXIT | 8.50% | 0.00% | -551.0 | – |
| Quant Multi Asset Allocation Fund | JIO PLATFORMS LIMITED | NEW | 0.00% | 6.31% | 421.7 | – |
| Quant Multi Asset Allocation Fund | quant Silver ETF - Direct Growth | ADD | 2.19% | 7.43% | 376.2 | 312.5% |
| Quant Multi Asset Allocation Fund | ITC LTD | ADD | 0.24% | 1.64% | 93.8 | 579.1% |
| Quant Multi Asset Allocation Fund | Premier Energies Limited | TRIM | 1.03% | 0.73% | -19.2 | -28.2% |

## Slide 3: Blue Star Limited

| Fund | Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |
|---|---|---|---:|---:|---:|---:|
| AlphaGrep Multi Asset Allocation Fund | Blue Star Limited | ADD | 0.49% | 0.70% | 0.3 | 44.9% |
| HSBC Multi Asset Allocation Fund | Blue Star Limited | HOLD | 0.00% | 0.00% | 0.0 | – |
| PGIM India Multi Asset Allocation Fund | Blue Star Limited | HOLD | 0.58% | 0.63% | 0.0 | 0.0% |

## Slide 4: JIO PLATFORMS LIMITED

| Fund | Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |
|---|---|---|---:|---:|---:|---:|
| Quant Multi Asset Allocation Fund | JIO PLATFORMS LIMITED | NEW | 0.00% | 6.31% | 421.7 | – |
| Sundaram Multi Asset Allocation Fund | JIO PLATFORMS LIMITED | NEW | 0.00% | 0.49% | 15.2 | – |
| Bank of India Multi Asset Allocation Fund | JIO PLATFORMS LIMITED | NEW | 0.00% | 1.49% | 5.3 | – |

## Slide 5: RELIANCE INDUSTRIES LTD.

| Fund | Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |
|---|---|---|---:|---:|---:|---:|
| Quant Multi Asset Allocation Fund | RELIANCE INDUSTRIES LTD. | EXIT | 8.50% | 0.00% | -551.0 | – |
| DSP Multi Asset Allocation Fund | RELIANCE INDUSTRIES LTD. | HOLD | 1.49% | 1.46% | 0.0 | 0.0% |
| HSBC Multi Asset Allocation Fund | RELIANCE INDUSTRIES LTD. | HOLD | 0.01% | 0.01% | 0.0 | – |
| UTI Multi Asset Allocation Fund | RELIANCE INDUSTRIES LTD. | TRIM | 0.70% | 0.64% | -3.9 | -8.5% |

## Slide 6: ITC LTD

| Fund | Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |
|---|---|---|---:|---:|---:|---:|
| Quant Multi Asset Allocation Fund | ITC LTD | ADD | 0.24% | 1.64% | 93.8 | 579.1% |
| HSBC Multi Asset Allocation Fund | ITC LTD | HOLD | 2.44% | 2.47% | 0.0 | 0.0% |
| Nippon India Multi Asset Allocation Fund | ITC LTD | ADD | 0.49% | 0.92% | 77.0 | 86.8% |
| Invesco India Multi Asset Allocation Fund | ITC LTD | HOLD | 0.95% | 1.01% | 0.5 | 4.5% |

## Slide 7: DSP Multi Asset Allocation Fund
Assets managed: ₹10,838 cr (was ₹10,820 cr in Sep 2026)

Biggest moves:

| Fund | Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |
|---|---|---|---:|---:|---:|---:|
| DSP Multi Asset Allocation Fund | DSP Nifty PSU Bank ETF | EXIT | 0.56% | 0.00% | -60.4 | – |
| DSP Multi Asset Allocation Fund | INFOSYS TECHNOLOGIES LTD | EXIT | 0.33% | 0.00% | -43.2 | – |
| DSP Multi Asset Allocation Fund | LARSEN AND TOUBRO LTD | ADD | 1.31% | 1.66% | 34.0 | 23.3% |
| DSP Multi Asset Allocation Fund | NTPC LTD | ADD | 0.96% | 1.23% | 32.1 | 31.6% |
| DSP Multi Asset Allocation Fund | ITC Hotels Limited | NEW | 0.00% | 0.26% | 28.7 | – |

## Slide 8: LARSEN AND TOUBRO LTD

| Fund | Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |
|---|---|---|---:|---:|---:|---:|
| DSP Multi Asset Allocation Fund | LARSEN AND TOUBRO LTD | ADD | 1.31% | 1.66% | 34.0 | 23.3% |
| AlphaGrep Multi Asset Allocation Fund | LARSEN AND TOUBRO LTD | ADD | 0.50% | 0.58% | 0.1 | 25.2% |
| HSBC Multi Asset Allocation Fund | LARSEN AND TOUBRO LTD | HOLD | 0.02% | 0.03% | 0.0 | – |
| Quant Multi Asset Allocation Fund | LARSEN AND TOUBRO LTD | HOLD | 1.47% | 1.49% | 0.0 | 0.0% |

## Slide 9: NTPC LTD

| Fund | Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |
|---|---|---|---:|---:|---:|---:|
| DSP Multi Asset Allocation Fund | NTPC LTD | ADD | 0.96% | 1.23% | 32.1 | 31.6% |
| AlphaGrep Multi Asset Allocation Fund | NTPC LTD | ADD | 0.81% | 1.17% | 0.6 | 64.3% |
| Sundaram Multi Asset Allocation Fund | NTPC LTD | NEW | 0.00% | 0.35% | 10.9 | – |
| Invesco India Multi Asset Allocation Fund | NTPC LTD | HOLD | 0.43% | 0.44% | 0.2 | 4.5% |

## Slide 10: Samsung Electronics Limited

| Fund | Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |
|---|---|---|---:|---:|---:|---:|
| DSP Multi Asset Allocation Fund | Samsung Electronics Limited | ADD | 0.58% | 0.58% | 10.4 | 19.7% |

## Slide 11: TECH MAHINDRA LIMITED

| Fund | Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |
|---|---|---|---:|---:|---:|---:|
| HSBC Multi Asset Allocation Fund | TECH MAHINDRA LIMITED | ADD | 0.94% | 3.04% | 60.7 | 174.8% |
| AlphaGrep Multi Asset Allocation Fund | TECH MAHINDRA LIMITED | NEW | 0.00% | 0.41% | 0.5 | – |
| Invesco India Multi Asset Allocation Fund | TECH MAHINDRA LIMITED | HOLD | 0.28% | 0.35% | 0.2 | 4.5% |
| Bank of India Multi Asset Allocation Fund | TECH MAHINDRA LIMITED | HOLD | 1.36% | 1.65% | 0.0 | 0.0% |

## Slide 12: INFOSYS TECHNOLOGIES LTD

| Fund | Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |
|---|---|---|---:|---:|---:|---:|
| DSP Multi Asset Allocation Fund | INFOSYS TECHNOLOGIES LTD | EXIT | 0.33% | 0.00% | -43.2 | – |
| HSBC Multi Asset Allocation Fund | INFOSYS TECHNOLOGIES LTD | HOLD | 0.00% | 0.00% | 0.0 | – |
| UTI Multi Asset Allocation Fund | INFOSYS TECHNOLOGIES LTD | HOLD | 1.61% | 1.98% | 2.0 | 1.6% |
| Invesco India Multi Asset Allocation Fund | INFOSYS TECHNOLOGIES LTD | HOLD | 1.16% | 1.46% | 0.8 | 4.5% |

## Slide 13: LT Foods Ltd

| Fund | Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |
|---|---|---|---:|---:|---:|---:|
| DSP Multi Asset Allocation Fund | LT Foods Ltd | EXIT | 0.01% | 0.00% | -0.6 | – |

## Slide 14: EICHER MOTORS LIMITED

| Fund | Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |
|---|---|---|---:|---:|---:|---:|
| DSP Multi Asset Allocation Fund | EICHER MOTORS LIMITED | NEW | 0.00% | 0.26% | 27.6 | – |
| UTI Multi Asset Allocation Fund | EICHER MOTORS LIMITED | TRIM | 1.22% | 0.25% | -65.1 | -79.8% |
| Invesco India Multi Asset Allocation Fund | EICHER MOTORS LIMITED | HOLD | 0.37% | 0.39% | 0.2 | 4.5% |
| Quantum Multi Asset Allocation Fund | EICHER MOTORS LIMITED | HOLD | 0.36% | 0.36% | 0.0 | 0.0% |

## Slide 15: CIE Automotive India Limited

| Fund | Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |
|---|---|---|---:|---:|---:|---:|
| DSP Multi Asset Allocation Fund | CIE Automotive India Limited | ADD | 0.36% | 0.45% | 13.3 | 37.4% |

## Slide 16: AlphaGrep Multi Asset Allocation Fund
Assets managed: ₹129 cr (was ₹116 cr in Sep 2026)

Biggest moves:

| Fund | Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |
|---|---|---|---:|---:|---:|---:|
| AlphaGrep Multi Asset Allocation Fund | Indian Oil Corporation Ltd. | ADD | 0.36% | 1.07% | 1.0 | 244.1% |
| AlphaGrep Multi Asset Allocation Fund | Oracle Financial Services Software Limited | ADD | 0.18% | 0.85% | 0.9 | 460.0% |
| AlphaGrep Multi Asset Allocation Fund | LUPIN LTD. | ADD | 0.33% | 0.96% | 0.8 | 221.4% |
| AlphaGrep Multi Asset Allocation Fund | LTIMINDTREE LIMITED | REENTRY | 0.00% | 0.66% | 0.8 | – |
| AlphaGrep Multi Asset Allocation Fund | Oberoi Realty Ltd | NEW | 0.00% | 0.62% | 0.8 | – |

## Slide 17: Nexus Select Trust

| Fund | Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |
|---|---|---|---:|---:|---:|---:|
| AlphaGrep Multi Asset Allocation Fund | Nexus Select Trust | ADD | 0.94% | 1.15% | 0.4 | 42.2% |

## Slide 18: HSBC Multi Asset Allocation Fund
Assets managed: ₹3,135 cr (was ₹3,141 cr in Sep 2026)

Biggest moves:

| Fund | Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |
|---|---|---|---:|---:|---:|---:|
| HSBC Multi Asset Allocation Fund | TECH MAHINDRA LIMITED | ADD | 0.94% | 3.04% | 60.7 | 174.8% |
| HSBC Multi Asset Allocation Fund | HSBC Mutual Fund | ADD | 9.02% | 10.52% | 60.0 | 22.3% |
| HSBC Multi Asset Allocation Fund | ICICI Prudential Asset Management Company Ltd | TRIM | 2.11% | 0.03% | -56.1 | -98.1% |
| HSBC Multi Asset Allocation Fund | DIVI'S LABORATORIES LTD | ADD | 0.17% | 1.74% | 48.7 | 847.1% |
| HSBC Multi Asset Allocation Fund | HDFC AMC LIMITED | TRIM | 1.54% | 0.03% | -47.9 | -97.9% |

## Slide 19: Prudent Corporate Advisory Services Ltd.

| Fund | Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |
|---|---|---|---:|---:|---:|---:|
| Sundaram Multi Asset Allocation Fund | Prudent Corporate Advisory Services Ltd. | TRIM | 0.65% | 0.44% | -5.1 | -27.1% |


CARD IMAGES (already made, in carousel order)
- 01-title.png
- 02-quant-multi-asset-allocation-fund.png: Quant Multi Asset Allocation Fund
- 03-blue-star-limited.png: Blue Star Limited
- 04-jio-platforms-limited.png: JIO PLATFORMS LIMITED
- 05-reliance-industries-ltd.png: RELIANCE INDUSTRIES LTD.
- 06-itc-ltd.png: ITC LTD
- 07-dsp-multi-asset-allocation-fund.png: DSP Multi Asset Allocation Fund
- 08-larsen-and-toubro-ltd.png: LARSEN AND TOUBRO LTD
- 09-ntpc-ltd.png: NTPC LTD
- 10-samsung-electronics-limited.png: Samsung Electronics Limited
- 11-tech-mahindra-limited.png: TECH MAHINDRA LIMITED
- 12-infosys-technologies-ltd.png: INFOSYS TECHNOLOGIES LTD
- 13-lt-foods-ltd.png: LT Foods Ltd
- 14-eicher-motors-limited.png: EICHER MOTORS LIMITED
- 15-cie-automotive-india-limited.png: CIE Automotive India Limited
- 16-alphagrep-multi-asset-allocation-fund.png: AlphaGrep Multi Asset Allocation Fund
- 17-nexus-select-trust.png: Nexus Select Trust
- 18-hsbc-multi-asset-allocation-fund.png: HSBC Multi Asset Allocation Fund
- 19-prudent-corporate-advisory-services-ltd.png: Prudent Corporate Advisory Services Ltd.
- 20-closing.png

CHAPTER CANDIDATES
- 2:24 Quant Multi Asset Allocation Fund (fund) first named
- 3:57 Blue Star Limited first named
- 4:53 JIO PLATFORMS LIMITED first named
- 5:14 RELIANCE INDUSTRIES LTD. first named
- 5:55 ITC LTD first named
- 6:13 ZYDUS LIFESCIENCE LTD ( EARLIER CADILLA) first named
- 12:27 PTC India Limited first named
- 16:33 DSP Multi Asset Allocation Fund (fund) first named
- 16:51 LARSEN AND TOUBRO LTD first named
- 17:02 NTPC LTD first named
- 17:10 Samsung Electronics Limited first named
- 18:50 NATIONAL STOCK EXCHANGE INDIA LTD first named
- 19:04 Timken India Limited first named
- 19:17 TECH MAHINDRA LIMITED first named
- 19:17 INFOSYS TECHNOLOGIES LTD first named
- 19:24 LT Foods Ltd first named
- 19:24 TATA MOTORS LIMITED first named
- 19:24 EICHER MOTORS LIMITED first named
- 19:34 CIE Automotive India Limited first named
- 20:12 SK Hynix Inc first named
- 21:07 Embassy Office Parks REIT first named
- 22:47 Nvidia Corp first named
- 24:11 Amazon.com Inc first named
- 24:11 Microsoft Corp first named
- 24:30 Nike Inc first named
- 28:25 Netflix Inc first named
- 28:42 AlphaGrep Multi Asset Allocation Fund (fund) first named
- 29:08 Nexus Select Trust first named
- 29:14 Brookfield India  REIT first named
- 31:38 Canara Robeco Multi Asset Allocation Fund (fund) first named
- 32:53 Axis Multi Asset Allocation Fund (fund) first named
- 33:03 HSBC Multi Asset Allocation Fund (fund) first named
- 36:46 Prudent Corporate Advisory Services Ltd. first named

SESSION
[0:01] Hello, welcome to the MMR for October and we'll review the multi-asset allocation schemes.
[0:10] It's been a while for the multi-asset allocation funds and and it's it's a good time to review them because
[0:19] a lot of action has been happening on on the commodities side.
[0:26] gold, silver, they have been dropped. Uh the MCX
[0:33] complex like the composite index that's been
[0:42] if we see it's roughly 10 and a half% down in November after a 5% fall in October.
[0:51] So, and from the highs of
[0:57] January with the highest inflows, it's if you'll see, it's almost 30% down.
[1:05] It's like how gold is it's mostly comprised of gold, but that's it's carnage out there.
[1:18] June, September, October, devastating months for
[1:25] commodities and worst time was to get in during January.
[1:32] Lot of my friends, my family members, even my wedding
[1:39] um it had to be purchased. We had purchased during some time in October
[1:47] last year but still some some some stuff does happen and even after telling
[1:54] people to avoid it it is a little difficult for them to understand when when things go
[2:03] vertical and rocket in 6 months 3 months even my father I had to convince him a lot to sell silver.
[2:14] But yeah, eventually it all worked out as we look into it with hindsight.
[2:24] Okay, we should now go to the quant multi-asset allocation fund which we'll start with the   (named: Quant Multi Asset Allocation Fund)
[2:35] we'll start with the actually we should go here and start
[2:43] with 0 west holdings and uh yes we have some
[2:49] exciting developments here uh where we we have added some rules which do highlightings
[2:58] um big accumulation say we have put it as 10% but normally a
[3:07] 20% increase in portfolio in the number of shares that's what the green highlights and
[3:14] uh we have several categories like big big accumulation and can provide in months here
[3:22] we have big big cash moves. If if there are some cash moves which changed during
[3:31] uh during the month, if someone has raised a lot of cash, it would uh
[3:42] and big disposals with again compare base month to target month and if there there
[3:51] are uh if there are any big changes?
[3:57] Yeah. So, big disposals like 15% new entries, new uh full exits are marked in red, new entries are marked in blue.   (named: Blue Star Limited)
[4:13] And uh yeah what I wanted to do is add more of these things uh where we increase the
[4:22] position by double or we have uh made some.
[4:30] So do do let us know if you want to add anything or we we can add that. uh but yeah this helps in identifying
[4:39] uh and filtering a lot of just going through the process quickly of what has been added what has been
[4:47] subtracted so yeah we'll start with quant   (named: Quant Multi Asset Allocation Fund)
[4:53] the Tandon uh Jio Platforms the aum is 6685   (named: JIO PLATFORMS LIMITED)
[5:02] crores which is marginal gain and over last month.
[5:14] New addition is Jio Platforms which came at the cost of Reliance Industries.   (named: JIO PLATFORMS LIMITED, RELIANCE INDUSTRIES LTD.)
[5:21] Reliance Industries did rally uh 10% in   (named: RELIANCE INDUSTRIES LTD.)
[5:30] oh it did it on uh 2nd of November. So yeah little little hurting
[5:40] but they have been switching in and out must have gotten into it in November seeing
[5:48] um yeah but they exited Reliance um   (named: RELIANCE INDUSTRIES LTD.)
[5:55] added to ITC which which is now 1.64% 64%   (named: ITC LTD)
[6:03] 109 crores uh but no major other changes apart from that in September
[6:13] they added indust 44% increase Zydus   (named: ZYDUS LIFESCIENCE LTD ( EARLIER CADILLA))
[6:20] Zydus life sciences uh in August they added so let's let's   (named: ZYDUS LIFESCIENCE LTD ( EARLIER CADILLA))
[6:27] see what the cash percentage is it's 15.7 74% cash.
[6:35] Uh September was 25 because of DEPS and net current assets
[6:44] miscellaneous holding. So in October again got back into gold
[6:51] which is I mean for starting accumulation it's good 10
[7:01] five but if if we could have waited out a little more here because November had a 10% fall in
[7:09] gold then debt holdings mostly the same.
[7:18] Yeah, we'll go and look uh through this.
[7:22] It it it's the ScanX um mutual fund reviews.
[7:29] So, yeah, Gold BeES. So, quant has Gold BeES which got reduced in October.   (named: Quant Multi Asset Allocation Fund)
[7:38] So, let's see major actions. major action is quant increased silver in October.   (named: Quant Multi Asset Allocation Fund)
[7:47] That's really a uh silver 001 silver 01. Yes.
[7:58] Now if you see this is all of red key of red here
[8:07] 18% down in October and then again 11% down in November.
[8:13] It's this must be hurting the multi-asset funds performance
[8:20] because they have increased it to 7% now. But if we go more by
[8:28] how MCX silver is there uh chart is very highly discouraging
[8:37] made a alltime high of 4 lakh 20 4 lakh 20,000
[8:45] on 29th of January within 3 days it made
[8:54] uh the major chunk of all and after that then recently it made fresh new lows in
[9:03] October which which is now again
[9:13] shouldn't have happened increasing um but okay
[9:23] Um another thing which they okay so uh September to
[9:31] October the gold is reduced by six and some bits where
[9:39] this is Gold BeES the Gold BeES October fall is 5% so it's
[9:50] uh it's roughly the same. They have not reduced a lot roughly the same
[10:02] but still okay let's also see how
[10:09] it progressed from November to so November December January February
[10:17] January they had 9 and a half February also they increased so
[10:25] March, April, May. But one thing is to notice silver uh silver they reduced all
[10:33] in January uh sorry December. They got out of silver in December. It was a
[10:40] little little early for for for them to be getting out. But
[10:48] but if if I were because January had 32% increase. So
[10:57] December uh 226 got to see silver case the equivalent price at which they got out was 23.
[11:10] They should have sold a little bit in this strength also in the last of the strength last.
[11:18] Yeah. But seeing this kind of fall like 29th December it's it's it's a
[11:27] it's a tough call. It's not easy to manage the position like that.
[11:33] But yeah, in January they were fully out.
[11:37] Gold is still held through. Gold they have held through red reduced a little but they've still held through. Silver
[11:45] they started the position again in June which got hammered. Now silver is getting hammered from their ETF also.
[11:57] Okay. Uh equity we have already seen.
[12:00] Okay. Just before that we want to do it once more for the yearly yearly holdings.
[12:13] So yearly holdings go back to 2021 but I don't think the fund was there.
[12:21] Okay. The fund was there in 2021 had just died.
[12:27] IRB Infra like weird set of stocks it used to hold at that point of time. PTC India   (named: PTC India Limited)
[12:36] V2 Dale V2 What is GIC Zydus   (named: ZYDUS LIFESCIENCE LTD ( EARLIER CADILLA))
[12:48] Stylum Stylum
[12:54] in 2021 exited in 2022 that
[13:02] Okay, let's remove this 2020 openings in 2022.
[13:15] We are I don't know how multi-asset was still the top performer last two years. I think it was good performance.
[13:26] Yeah, these arbitrage positions they mostly don't matter a lot.
[13:33] But we'll have to see through it. Yeah.
[13:41] Okay. Okay. Okay.
[13:46] So, gold it was 13% in 2022, 8 12% in 2023, then
[13:54] 70% reduction in 2024.
[13:59] But that's when the gold rally did happen again. they got back in 2026
[14:07] and silver 3 and a half five 8
[14:13] and a half% in 2025 and full exit in
[14:20] but silver they had accumulated through various
[14:27] three to four but they all all of them exited in 2026 six.
[14:34] They caught the silver rally quite pretty good.
[14:46] Uh infrastructure investment trust indust all exited nothing is there currently.
[14:58] REITs rates see monthly.
[15:18] uh the change is in the percentage of the portfolio not in the percentage of shares because bar was 8.3 and then it's
[15:25] 9.31 but the number of shares stood the same it's mostly the movement so this movement
[15:34] is lot governed by so we cannot say directly but
[15:42] yeah knowledge reality trust 66 we saw
[15:48] in March. So it reports of March but yeah currently there are no REITs
[15:58] no InvITs nothing of that sort just
[16:10] just a 8% gold allocation
[16:18] and another 8% silver allocation which is increased by roughly three and
[16:26] 3 and a half 4% in from September to October.
[16:33] Cool. So we'll next move on to DSP.   (named: DSP Multi Asset Allocation Fund)
[16:41] So DSP has a more varied set of stocks which they have   (named: DSP Multi Asset Allocation Fund)
[16:51] international equity also here L&T 10,800 crores nothing   (named: LARSEN AND TOUBRO LTD)
[17:02] marginal changes uh increased in L&T NTPC   (named: LARSEN AND TOUBRO LTD, NTPC LTD)
[17:10] DF Samsung. Okay.   (named: Samsung Electronics Limited)
[17:17] 20% increase in Samsung.   (named: Samsung Electronics Limited)
[17:25] This should be 15. Now we get this.
[17:33] Okay. Samsung got into August.   (named: Samsung Electronics Limited)
[17:42] some electronics.
[17:49] Um, let's see. Only stocks
[17:55] uh in Samsung C. I think this is the one Samsung electronics.   (named: Samsung Electronics Limited)
[18:05] Yes.
[18:09] This is the one
[18:21] July fresh bought in August and then increase
[18:29] in October which is 20%. But still it's very late
[18:38] when you're getting into it. After a fall you don't it's it's it's not true to what you should be doing.
[18:50] Okay. They made entries in September in NSE   (named: NATIONAL STOCK EXCHANGE INDIA LTD)
[18:57] which was I think the placement anchor placement and
[19:04] Timken Capital goods HDFC live   (named: Timken India Limited)
[19:17] and October they have got out of Tech, Infosys,   (named: INFOSYS TECHNOLOGIES LTD, TECH MAHINDRA LIMITED)
[19:24] LT Foods, Reduce, Tata Motors, Passenger Vehicles. New entries in October are ITC, Eicher Motors,   (named: EICHER MOTORS LIMITED, ITC LTD, LT Foods Ltd, TATA MOTORS LIMITED)
[19:34] top 15 20 stocks, CIE Automotive, that's a 37% increase.   (named: CIE Automotive India Limited)
[19:43] CIE Automotive   (named: CIE Automotive India Limited)
[19:59] And yeah, the chart is not very encouraging,
[20:12] but it still has SK Hynix.   (named: SK Hynix Inc)
[20:16] It's not gotten out. Not reduced a single share in the last in this fall.
[20:38] It's just like chart of silver.
[20:47] just how bubbles are government of India securities
[20:56] 3 and a half% reduction they did redeem a lot of securities so where have they increase
[21:07] August 26 derivatives futures equal weight equal weight nifty50 50 embassy.   (named: Embassy Office Parks REIT)
[21:16] Okay. So, they have increased the cash position in October.
[21:25] That's weird. From 5% to 9%.
[21:32] Starting November from hindsight we see that this cash should have been deployed till now.
[21:41] Yeah. Let's let's see how yearly have they performed and mutual. So
[21:51] 2024 2025 2024 profit booking and then 2026 8%.
[22:01] Nifty50 equal weight entering 2026 March
[22:07] DSP silver ETF. Okay. So silver ETF 3 and a half% which is   (named: DSP Multi Asset Allocation Fund)
[22:16] 52% now but we'll have to look into this month
[22:23] and foreign equity reduced reduced reduced reduced
[22:30] everything global healthcare S&P 500 energy everything seems to have reduced
[22:40] Nothing much. Let's see. Fresh is part they have
[22:47] added Nvidia. Nvidia in 2026. Yes.   (named: Nvidia Corp)
[22:54] Is it during this month which they added?
[23:05] Okay,
[23:22] 15% increase in stocks held in Nvidia in September.   (named: Nvidia Corp)
[23:37] Like what a what a catching of top man.
[23:51] This is little disappointing from this.
[23:57] And they got in 2026 only. Let's let's see which months they have actually gotten into it because till
[24:04] 2025 2024 they have not tra in it. See about other
[24:11] Amazon 2026 Microsoft they have been holding SK Hynix also they got in 2026   (named: Amazon.com Inc, Microsoft Corp, SK Hynix Inc)
[24:19] let's see which month exactly but
[24:30] Nike Okay,   (named: Nike Inc)
[24:40] there's also Taiwan semiconductor rad sold out in 2025.
[24:49] Okay, now let's do major actions.
[24:54] Monthly increased So major actions are in stocks.
[25:05] Um okay let's see change monthly not equity. Uh yeah, equity.
[25:14] Let's see when they caught into Nvidia.   (named: Nvidia Corp)
[25:17] Nvidia in December 2025 constantly increasing the position through   (named: Nvidia Corp)
[25:27] not ded increasing.
[25:31] Now in October it fell very very bad chasing the stocks.
[25:42] Let's see. SK Hynix.   (named: SK Hynix Inc)
[25:47] SK Hynix they have been holding it for for a while. Yes. From November 2025.   (named: SK Hynix Inc)
[26:01] November 2025 means it's it was
[26:08] still after a lot of rally but you see here
[26:16] after it got up tripled after it tripled and then here definitely tripled.
[26:26] May May to November it tripled and then it tripled again.
[26:42] Triple and then tripled. What? What? Unbelievable.
[26:58] So November 2025 is when they got into it.
[27:07] Since then the the record suggests March reduced lot.
[27:17] March you slot 21% fall in March.
[27:27] Okay.
[27:30] But after March
[27:39] I think did half the position in July but it fell 30% again July. I don't think they have been making a lot of
[27:48] changes in the number of stocks they have had it. Yes, July.
[28:02] They should have gotten out. Should have gotten out. That's And Samsung buying in August. That's total madness.   (named: Samsung Electronics Limited)
[28:16] trust a lot of money with these guys.
[28:25] Nvidia, Netflix July.   (named: Netflix Inc, Nvidia Corp)
[28:34] Okay, that's the stock bit of it.
[28:42] You already seen funds. So now let's move on to AlphaGrep.   (named: AlphaGrep Multi Asset Allocation Fund)
[28:49] Let's see what they have done gold. Nothing much REITs.
[28:59] Yes, they have some amount of REITs mostly increasing through September.
[29:08] Fresh entry is tripled in Nexus knowledge reality   (named: Nexus Select Trust)
[29:14] mind space new in new entry in Brookfield in September.   (named: Brookfield India  REIT)
[29:26] So that's that part. Let's see how gold
[29:32] 4 and a half% gold has to be the best performing fund then in in terms of multi asset.
[29:45] Let's see if the person does not have gold. Mostly foreign equity they won't have,
[29:53] silver very minor chunk in there.
[30:01] Um part uh this is the we don't want large and
[30:10] midcap fund. We want the multi-asset funds
[30:18] and we want let's remove all this 1 3 6 2
[30:27] 5 10 let's see 1 month actually
[30:34] 1 month return is this let's remove the 10 month 10 years and add a pointto-oint
[30:40] return. So pointtooint return we will start from October
[30:50] if today's witness day 18 we'll start with Sunday 18 and
[30:57] November 20th.
[31:09] So this point to point return mostly it's it's uh
[31:17] it's this okay we'll we'll just add this November
[31:29] month only and see what's happening so
[31:38] Canara Robeco has been the outperformer here along with Grow   (named: Canara Robeco Multi Asset Allocation Fund)
[31:47] Capital Mind Access but I I don't see any of the
[31:53] selected funds. Okay, DSP is min uh two and qu here.   (named: DSP Multi Asset Allocation Fund)
[32:11] Okay.
[32:15] Okay. Let's do 3 months. 3 months is wise.
[32:25] AlphaGrep 1 month is negative.   (named: AlphaGrep Multi Asset Allocation Fund)
[32:33] Okay. Okay. Okay. I think uh the quant multi-asset fund   (named: Quant Multi Asset Allocation Fund)
[32:40] uh goes into some other category not in the if we will have to see um but yeah.
[32:50] Okay. Let's do 6 months.
[32:53] 6 month again. Canara is coming out on the top axis. It's moved up a little.   (named: Axis Multi Asset Allocation Fund, Canara Robeco Multi Asset Allocation Fund)
[33:03] HSBC want. Okay. Quant. Here it is.   (named: HSBC Multi Asset Allocation Fund, Quant Multi Asset Allocation Fund)
[33:13] One year wise. It's Canara still on the top. Four.   (named: Canara Robeco Multi Asset Allocation Fund)
[33:21] Let's see. 2 years DSP quant   (named: DSP Multi Asset Allocation Fund, Quant Multi Asset Allocation Fund)
[33:28] 3 years again quant and DSP 5 years   (named: DSP Multi Asset Allocation Fund, Quant Multi Asset Allocation Fund)
[33:37] but this point to point let's see point to point Canara five and half%   (named: Canara Robeco Multi Asset Allocation Fund)
[33:46] um damn sure all of the funds which are okay DSP also has given 4.16%   (named: DSP Multi Asset Allocation Fund)
[33:53] but market is up and quant is 1.87%.   (named: Quant Multi Asset Allocation Fund)
[34:06] AlphaGrep is minus.33. Okay.   (named: AlphaGrep Multi Asset Allocation Fund)
[34:11] What what is driving performance?
[34:18] But it's it's only one year since Canara has been listed.   (named: Canara Robeco Multi Asset Allocation Fund)
[34:26] And still we should see what they are holding.
[34:38] Multi asset one 2.3
[34:49] percentage 4,333 G nova
[35:01] reduced eternal quarter bank this top 78 is the ones are the ones
[35:10] which are driving don't have any foreign exposure
[35:18] let's see what about gold no gold no silver.
[35:27] Let's see if that is actually true.
[35:41] Okay, they have gold
[35:49] and till January they had gold in January they reduced everything February
[35:58] great call riding riding riding and
[36:05] get out 909 gold they did not get out
[36:11] June 18% reduction
[36:17] and September I think that's the fall
[36:28] but it should show up SH
[36:37] it does not have the cash was eight and then seven but the cash roughly the same same nothing
[36:46] much but little prudent on the gold and silver side   (named: Prudent Corporate Advisory Services Ltd.)
[36:53] that's it for multi-asset we'll see the next
