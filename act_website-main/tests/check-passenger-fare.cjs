// Isolated JSX and payment handoff. No browser, provider or network.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const ts = require("typescript");
const vm = require("node:vm");
const copy = require("../src/dictionaries/customer-runtime.json");
const components = "src/components/_components/";
function load(file, dependencies = {}) {
  const result = ts.transpileModule(fs.readFileSync(file, "utf8"), {
    fileName: file, reportDiagnostics: true,
    compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX }
  });
  assert.equal(result.diagnostics.length, 0, file);
  const exports = {};
  vm.runInNewContext(result.outputText, { exports, console, process: {env:{}},
    require: name => dependencies[name] ?? {} }, {timeout: 1500, filename: file});
  return exports;
}
const api = load("src/lib/passenger-fare.ts");
const {fareSummary, fareText, matchesQuote} = api;
for (const [people,share] of [[1,null],[2,2033],[3,1355],[4,1017],[0,null],[1.5,null]]) {
  const fare = fareSummary("40.66",0,people);
  assert.equal(fare.total,4066);
  assert.equal(fare.share,share);
  assert.equal(fare.includedAirport,null);
}
assert.equal(fareSummary(50.66,10,2).includedAirport,1000);
assert.equal(fareSummary(40.66,60,2).includedAirport,null);
for (const bad of [null,undefined,"",0,-1,NaN,Infinity,"40.661","40.66 GBP",true]) {
  assert.equal(fareSummary(bad,0,2),null);
  assert.equal(matchesQuote(bad,bad),false);
}
for (const lang of Object.values(copy)) {
  for (const key of ["vehicleTotal","approxPerson","includedAirport","newQuote","quoteChanged"]) assert.ok(lang[key]);
}
const jsx = (type,props) => ({type,props});
function flatten(node) {
  if (Array.isArray(node)) return node.flatMap(flatten);
  if (!node?.props) return [node];
  return [node,...flatten(node.props.children)];
}
async function check(locale,amount) {
  const events = [];
  const requests = [];
  const deps = {
    "@/lib/vehicle-presentation":{vehicleExample:()=>"",passengerCapacityLabel:()=>""},
    "../../../../i18n.config":{localizedVehicleValue:()=>""},
    "react/jsx-runtime": {jsx,jsxs:jsx},
    react:{useRef:()=>({}),useEffect:()=>{},useState:v=>[v,next=>events.push(next)]},
    "@/lib/customer-runtime":{runtimeText:(l,k)=>copy[l][k]},
    "@/lib/customer-text":{customerText:(_,s)=>s},
    "./booking-text":{bookingText:(_,s)=>s},
    "@/lib/minutesToTimeString":{MinutesToTimeString:()=>""},
    "@/lib/passenger-fare":api,
    "@/lib/api/postData":{postData:async({body})=>{
      requests.push(body);
      if (amount==="stale") throw Object.assign(new Error("changed"),{code:"quote_changed"});
      return {price_breakdown:{total_cost:amount},client_secret:amount==="no-secret" ? "" : "synthetic"};
    }}
  };
  const Choose = load(components+"bookTaxi/ChooseCar.tsx",deps).default;
  for (const passengerCount of [1,4,5]) {
    const card = flatten(Choose({locale,passengerCount,Choose_car:{},tripDate:"2026-12-30",
      rideOptions:{car_type:[{id:1,max_passengers_count:4,total_cost:40.66,airport_access_fee:8}]}}));
    assert.ok(card.includes(fareText(4066,locale)));
    assert.ok(card.includes(fareText(800,locale)));
    assert.equal(card.includes(fareText(1017,locale)),passengerCount===4);
    assert.equal(card.includes(copy[locale].approxPerson),passengerCount===4);
  }
  deps["@stripe/react-stripe-js"]={useStripe:()=>null,useElements:()=>null};
  const Pay = load(components+"stripe/CheckoutForm.tsx",deps).default;
  const checkout = flatten(Pay({locale,bookingTotal:40.66,trans:{form:{check:{}}},policy_and_terms:{}}));
  assert.ok(checkout.includes(fareText(4066,locale)));
  const Review = load(components+"bookTaxi/ConfirmFlightDetails.tsx",deps).default;
  const data = {routePoints:[],date:"2026-12-30",passengerDetails:{},flightDetails:{},
    additionalRequirements:{},childInfantTravel:{},numberOfPassengers:4,total_cost:40.66,
    transfer_fare:33.88,regular_vat:6.78,airport_access_fee:0};
  const tree = flatten(Review({locale,data,trans:{Confir_flight_details:{vat_20:"FORBIDDEN"},Additional_Information:{}},
    setClientSecret:v=>events.push(v),setStep:v=>events.push(v),setPaymentTotal:v=>events.push(v)}));
  const strings = tree.filter(v=>typeof v==="string").join(" ");
  assert.ok(strings.includes(fareText(4066,locale)));
  assert.doesNotMatch(strings,/FORBIDDEN|33\.88|6\.78|commercial uplift|ضريبة/i);
  const submit = tree.find(n=>n?.props?.onClick?.name==="onSubmit").props.onClick;
  await Promise.all([submit(),submit()]);
  assert.equal(requests.length,1);
  assert.equal(requests[0].quoted_total_pence,4066);
  for(const field of ["transfer_fare","regular_vat","total_cost","min_adjustment"]) {
    assert.ok(!(field in requests[0]));
  }
  if (amount==="40.66") assert.deepEqual(events.filter(v=>typeof v!=="boolean").slice(-3),["synthetic",40.66,8]);
  else {
    assert.ok(events.includes(amount==="no-secret" ? "paymentStartFailed" : "quoteChanged"));
    assert.ok(!events.includes(8) && !events.includes("synthetic"));
  }
}
(async()=>{
  for (const locale of ["en","ar"]) for (const amount of ["40.66",40.67,40.65,undefined,"no-secret","stale"]) await check(locale,amount);
  for(const file of ["bookTaxi/index","bookTaxi/ChooseCar","stripe/CheckoutForm"]) {
    const source=fs.readFileSync(components+file+".tsx","utf8");
    assert.equal(ts.createSourceFile(file+".tsx",source,ts.ScriptTarget.Latest).parseDiagnostics.length,0);
  }
  console.log("PASS passenger fare, group rounding, included airport fee, EN/AR review, matching and changed handoffs, JSX syntax");
})().catch(e=>{console.error(e);process.exitCode=1});
