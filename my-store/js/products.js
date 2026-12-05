// პროდუქტების სია. აქ შეცვალეთ სახელები, ფასები და აღწერები.
// ფოტოები: images/products/ საქაღალდეში. id უნდა იყოს უნიკალური.

const PRODUCTS = [
  {
    id: 1,
    name: "MacBook Pro",
    category: "ტექნიკა",
    price: 5200,
    description: "ნაცრისფერი MacBook Pro დიდი ეკრანით და განათებული კლავიატურით. ზუსტი მახასიათებლები დააზუსტეთ გამყიდველთან.",
    images: ["images/products/macbook-pro-1.jpg", "images/products/macbook-pro-2.jpg"],
  },
  {
    id: 2,
    name: "ჰაკათონის ჰუდი",
    category: "ტანსაცმელი",
    price: 85,
    description: "შავი ჰუდი ლურჯ-მწვანე წარწერით I prompt therefore, I am. ახალია, ცელოფანშია შეფუთული.",
    images: ["images/products/hoodie-1.jpg", "images/products/hoodie-2.jpg", "images/products/hoodie-3.jpg"],
  },
  {
    id: 3,
    name: "ტერმოსი",
    category: "აქსესუარები",
    price: 35,
    description: "შავი მეტალის ბოთლი კარაბინით. აქვს UG-ის ლოგო და თბილისის ფერადი ილუსტრაცია.",
    images: ["images/products/thermos-1.jpg"],
  },
  {
    id: 4,
    name: "ჩანთა",
    category: "აქსესუარები",
    price: 20,
    description: "თეთრი ბამბის ჩანთა წითელი ქართული წარწერით. მოსახერხებელია წიგნებისა და ყოველდღიური ნივთებისთვის.",
    images: ["images/products/tote-bag-1.jpg"],
  },
  {
    id: 5,
    name: "ბლოკნოტი",
    category: "საკანცელარიო",
    price: 15,
    description: "შავი ყდის ბლოკნოტი პიქსელური დიზაინით და წარწერით I prompt therefore, I am.",
    images: ["images/products/notebook-1.jpg", "images/products/notebook-2.jpg"],
  },
  {
    id: 6,
    name: "კალამი",
    category: "საკანცელარიო",
    price: 3,
    description: "თეთრი ავტომატური კალამი TBC Tech-ის ლოგოთი.",
    images: ["images/products/pen-1.jpg"],
  },
];
