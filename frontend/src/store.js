import { createStore, combineReducers, applyMiddleware, compose } from 'redux';
import keplerGlReducer, { enhanceReduxMiddleware } from '@kepler.gl/reducers';
import { DEFAULT_LAYER_GROUPS } from '@kepler.gl/constants';

export const OPENFREEMAP_DARK_STYLE = {
  id: 'openfreemap_dark',
  label: 'OpenFreeMap Dark',
  url: 'https://tiles.openfreemap.org/styles/dark',
  layerGroups: DEFAULT_LAYER_GROUPS
};

export const OPENFREEMAP_LIBERTY_STYLE = {
  id: 'openfreemap_liberty',
  label: 'OpenFreeMap Liberty',
  url: 'https://tiles.openfreemap.org/styles/liberty',
  layerGroups: DEFAULT_LAYER_GROUPS
};

export const OPENFREEMAP_MAP_STYLES = [
  OPENFREEMAP_DARK_STYLE,
  OPENFREEMAP_LIBERTY_STYLE
];

const customizedKeplerReducer = keplerGlReducer.initialState({
  uiState: {
    activeSidePanel: null,
    currentModal: null
  },
  mapState: {
    latitude: 40.7503,
    longitude: -73.9883,
    zoom: 15.2,
    pitch: 35,
    bearing: 0
  },
  mapStyle: {
    styleType: 'openfreemap_dark',
    mapStylesReplaceDefault: true,
    mapStyles: {
      openfreemap_dark: OPENFREEMAP_DARK_STYLE,
      openfreemap_liberty: OPENFREEMAP_LIBERTY_STYLE
    }
  }
});

const rootReducer = combineReducers({
  keplerGl: customizedKeplerReducer
});

const middlewares = enhanceReduxMiddleware([]);

export function createGeoPulseStore() {
  return createStore(rootReducer, {}, compose(applyMiddleware(...middlewares)));
}
