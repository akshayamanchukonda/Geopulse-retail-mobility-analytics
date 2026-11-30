import React from 'react';
import ReactDOM from 'react-dom/client';
import { Provider } from 'react-redux';
import 'maplibre-gl/dist/maplibre-gl.css';
import App from './App';
import { createGeoPulseStore } from './store';

const store = createGeoPulseStore();

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <Provider store={store}>
      <App />
    </Provider>
  </React.StrictMode>
);
