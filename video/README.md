# Agent Guard — პრომო ვიდეო (Remotion)

~50 წამიანი პრომო, 1920×1080, 30 fps. სტილი: მონოქრომი, მუქი და ღია სცენები, ბუნდოვნიდან მკვეთრამდე
ტექსტი, UI-ის ნამდვილი სკრინშოტები 3D ბრაუზერში და „ამოფრენილი“ ბარათები.

სცენები (`src/Promo.tsx`, `SCENES`): ბიუჯეტი 250₾ → 589₾ · „ერთი დამალული წინადადება" · Agent Guard ·
01 მანდატი · 02 Firewall · „ბიუჯეტს აჭარბებს? შენ წყვეტ" · 03 TBC გადახდა · სკრინშოტების კედელი · ფინალი.

## გაშვება (Windows და Linux ერთნაირად)

საჭიროა Node.js 18+.

```
cd video
npm install
npm run studio      # ბრაუზერში რედაქტორი და წინასწარი ნახვა
npm run render      # out/agent-guard-promo.mp4
```

- ტექსტები და დრო: `src/Promo.tsx` (ზედა `SCENES` ობიექტი წამებში).
- ფერები და შრიფტი: `src/theme.ts` (Noto Sans Georgian Variable, ვიწრო `wdth` ლოგოსთვის).
- სკრინშოტები: `public/ui/*.png` (Streamlit UI, 2x). ჩაანაცვლეთ იმავე სახელით.
- მუსიკა: ჩადეთ `public/music.mp3` და `Promo`-ში დაამატეთ `<Audio src={staticFile("music.mp3")} />`.

Remotion უფასოა ინდივიდებისა და 3-მდე თანამშრომლიანი გუნდებისთვის (იხ. Remotion-ის LICENSE).
