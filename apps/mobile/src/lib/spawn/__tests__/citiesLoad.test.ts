const mockRead = jest.fn();
jest.mock('../cityData.json', () => {
  mockRead();
  return { countries: { FR: 'France' }, cities: 'Lyon\tFR\tlyon' };
});

it('reads the city list when it is first searched, not when the app loads the form', () => {
  // What the app imports at start: the form, and with it the search.
  jest.requireActual('@/components/spawn/SpawnForm');
  const { searchCities } = jest.requireActual<typeof import('../cities')>('../cities');
  expect(mockRead).not.toHaveBeenCalled();

  expect(searchCities('lyo')).toEqual(['Lyon, France']);
  expect(mockRead).toHaveBeenCalledTimes(1);
  searchCities('lyon');
  expect(mockRead).toHaveBeenCalledTimes(1);
});
