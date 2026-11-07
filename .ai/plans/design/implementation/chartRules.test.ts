import { describe,it,expect } from 'vitest';
import {stackBottomToTop,stackLegendTopToBottom,entityOrderHighToLow,calculateScatterAxes,buildYtdWindows,axisPaperPosition,channelStackBottomToTop,channelLegendTopToBottom} from './chartRules';
const rows=[{id:'small',label:'S',total:10},{id:'large',label:'L',total:50},{id:'other',label:'Others',total:1000,isOthers:true}];
describe('MKOBI v2 invariant rules',()=>{
 it('stack bottom to top = large, small, Others',()=>expect(stackBottomToTop(rows).map(x=>x.id)).toEqual(['large','small','other']));
 it('legend top to bottom = Others, small, large',()=>expect(stackLegendTopToBottom(rows).map(x=>x.id)).toEqual(['other','small','large']));
 it('entity order high to low but Others last',()=>expect(entityOrderHighToLow(rows).map(x=>x.id)).toEqual(['large','small','other']));
 it('YTD Jan1 cutoff despite global selected date start April',()=>expect(buildYtdWindows([2022,2023,2024],'2024-09-15').map(w=>w.end)).toEqual(['2022-09-15','2023-09-15','2024-09-15']));
 it('YTD Feb29 clamps to Feb28 for non-leap years',()=>expect(buildYtdWindows([2023,2024],'2024-02-29')[0].end).toBe('2023-02-28'));
 it('weighted Y mean differs from unweighted dot means',()=>{
  const s=calculateScatterAxes([{id:'a',ratingSum:500,weeksOnAir:5},{id:'b',ratingSum:800,weeksOnAir:10},{id:'others',ratingSum:9999,weeksOnAir:1,isOthers:true}]);
  expect(s?.xCenter).toBe(7.5);
  expect(s?.yCenter).toBeCloseTo(1300/15,10);
  expect(s?.points.length).toBe(2);
  expect(axisPaperPosition(s!.xCenter,0,15)).toBe(.5);
 });
});

// Chart 10 only — channel stack order and matching right-hand legend.
describe('Распределение по телеканалам — сортировка рядов',()=>{
  const channelData=[
    {channelId:'a',rating:8},{channelId:'b',rating:25},
    {channelId:'a',rating:20},{channelId:'b',rating:2},
    {channelId:'c',rating:9},
  ];
  it('largest channel at the bottom (sum across entities)',()=>{
    expect(channelStackBottomToTop(channelData)).toEqual(['a','b','c']);
  });
  it('right-hand legend top-to-bottom mirrors stack top-to-bottom',()=>{
    expect(channelLegendTopToBottom(channelData)).toEqual(['c','b','a']);
  });
});
