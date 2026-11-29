// { component: {cv: 0.4, interview: 0.6}, criteria: {cv: {...}, interview: {...}} }
export function defaultWeights(model) {
  return {
    component: Object.fromEntries(model.components.map((c) => [c.id, c.weight])),
    criteria: Object.fromEntries(
      model.components.map((c) => [c.id, Object.fromEntries(c.criteria.map((k) => [k.id, k.weight]))]),
    ),
  };
}
