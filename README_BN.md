# DramaShorts Studio — Portable Windows Build Project

এই প্যাকেজটি Windows 10/11 64-bit-এর জন্য portable `.exe` ফোল্ডার তৈরি করার project। **এটি নিজে থেকে প্রস্তুত `.exe` নয়।** Windows build runner (যেমন GitHub Actions) দিয়ে build সম্পন্ন হলে `DramaShortsStudio` ফোল্ডারের ভিতরে `DramaShortsStudio.exe` ও প্রয়োজনীয় runtime/FFmpeg থাকবে। সেই সম্পূর্ণ ফোল্ডার ZIP করে অন্য Windows PC-তে কপি করে চালানো যাবে; target PC-তে Python/FFmpeg ইনস্টল করতে হবে না।

## Portable build পাওয়ার সহজ উপায়: GitHub Actions

1. এই ZIP extract করে ফাইলগুলো একটি নতুন GitHub repository-তে upload করুন।
2. GitHub repository-তে **Actions** tab খুলুন।
3. **Build portable Windows app** workflow নির্বাচন করে **Run workflow** চাপুন।
4. Build সফল হলে workflow run-এর নিচে **Artifacts** থেকে `DramaShortsStudio-Portable-Windows-x64` ZIP ডাউনলোড করুন।
5. ZIP extract করুন। `DramaShortsStudio` ফোল্ডারটি পুরোপুরি কপি করুন; শুধু EXE আলাদা করে নেবেন না।
6. ওই ফোল্ডারের `DramaShortsStudio.exe`-তে ডাবল-ক্লিক করুন।

## Local build (শুধু build করার Windows PC-তে)

`build_windows.bat` চালালে Python 3.11 build PC-তে থাকতে হবে। এটি target office PC-তে চালানোর জন্য নয়।

## বর্তমান ফিচার ও সীমাবদ্ধতা

- ভিডিও Import ও preview।
- Start/End সময় দিয়ে ম্যানুয়ালি ক্লিপ নির্বাচন।
- OpenCV Haar face detection দিয়ে 9:16, 1080×1920 crop; দুইটি মুখ পেলে একই ফ্রেমে রাখার চেষ্টা।
- MP4 H.264/AAC export; FFmpeg build-এর সঙ্গে bundle করার ব্যবস্থা।
- No Subtitle default। English SRT burn-in এখনো বাস্তবায়িত হয়নি; UI-তে পরবর্তী সংস্করণ হিসেবে চিহ্নিত।
- নাটক বিশ্লেষণ করে স্বয়ংক্রিয় highlight/সেরা ক্লিপ নির্বাচন এখনো বাস্তবায়িত নয়।
- Face detection AI tracking-এর সমতুল্য নয়; দ্রুত নড়াচড়া, profile, low light বা মুখ আড়াল হলে ভুল করতে পারে।

## গুরুত্বপূর্ণ

এই workflow Windows cloud runner-এ build করে। GitHub account/repository ও workflow চালানোর অনুমতি প্রয়োজন। Build সফল না হওয়া পর্যন্ত এটিকে সম্পূর্ণ tested portable app হিসেবে গণ্য করবেন না।
